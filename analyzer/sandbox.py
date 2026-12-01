"""Run a repository's own Python tests in a throwaway Podman container. Local use only (see Settings).

Two containers share one temporary volume:
  1. install  pip installs pytest and the repository's requirements*.txt into a venv (network: PyPI only)
  2. test     runs the selected tests with --network=none, memory/CPU/process limits, a read-only copy of the
              code and a time limit; results come back as JUnit XML.
The repository on disk is never modified: a copy (the analysed revision, or the working folder) is used.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from analyzer.repo import WORKING, RepoAccess, RepoError

_NODEID = re.compile(r"^[A-Za-z0-9_./-]+\.py(::[A-Za-z0-9_\[\]-]+)*$")
_IGNORE = shutil.ignore_patterns(".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache", "data")


def validate_nodeids(nodeids: list[str], root: Path) -> list[str]:
    if not nodeids:
        raise RepoError("Choose at least one test to run.")
    if len(nodeids) > 200:
        raise RepoError("At most 200 tests per run.")
    clean = []
    for n in nodeids:
        if not _NODEID.match(n) or ".." in n or n.startswith("/"):
            raise RepoError(f"Not a pytest test id: {n!r}")
        if not (root / n.split("::")[0]).is_file():
            raise RepoError(f"Test file not found in this version: {n.split('::')[0]}", status=404)
        clean.append(n)
    return clean


def checkout_copy(access: RepoAccess, rev: str, dest: Path) -> None:
    """Materialise the analysed version in `dest` without touching the repository's working folder."""
    if rev == WORKING:
        shutil.copytree(access.path, dest, ignore=_IGNORE, dirs_exist_ok=True)
        return
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest / ".src.tar"
    with archive.open("wb") as fh:
        access.repo.archive(fh, treeish=rev, format="tar")
    shutil.unpack_archive(str(archive), str(dest), filter="data")  # no absolute paths, links out of dest, devices
    archive.unlink()


def build_commands(podman: str, image: str, code: Path, out: Path, volume: str, name: str, nodeids: list[str]) -> tuple[list[str], list[str]]:
    install = [
        podman, "run", "--rm", "--name", f"{name}-install", "--memory", "2g", "--cpus", "2", "--pids-limit", "512",
        "-v", f"{code}:/work:ro,Z", "-v", f"{volume}:/venv", image, "sh", "-c",
        "python -m venv /venv && /venv/bin/pip install -q --disable-pip-version-check pytest"
        " && for f in /work/requirements*.txt; do [ -f \"$f\" ] && /venv/bin/pip install -q -r \"$f\" || true; done",
    ]
    test = [
        podman, "run", "--rm", "--name", f"{name}-test", "--network=none", "--memory", "1g", "--cpus", "1",
        "--pids-limit", "256", "--cap-drop=ALL", "--security-opt", "no-new-privileges",
        "-v", f"{code}:/work:ro,Z", "-v", f"{volume}:/venv:ro", "-v", f"{out}:/out:Z",
        "-w", "/work", "-e", "PYTHONPATH=/work/src:/work", "-e", "PYTHONDONTWRITEBYTECODE=1",
        image, "/venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=/out/report.xml", *nodeids,
    ]
    return install, test


def parse_junit(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    results = []
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome, message = "passed", ""
        for tag in ("failure", "error", "skipped"):
            el = case.find(tag)
            if el is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                message = (el.get("message") or el.text or "")[:500]
                break
        file = (case.get("file") or case.get("classname", "").replace(".", "/") + ".py")
        results.append({"test": f"{case.get('classname')}::{case.get('name')}", "file": file, "outcome": outcome,
                        "seconds": float(case.get("time") or 0), "message": message})
    return results


def run_tests(access: RepoAccess, rev: str, nodeids: list[str], settings: Any, runner=subprocess.run) -> dict[str, Any]:
    if not settings.allow_test_sandbox:
        raise RepoError("Running tests is disabled on this server. Run CodeGuard AI locally to use the sandbox.", status=403)
    podman = shutil.which("podman")
    if podman is None:
        raise RepoError("Podman is not installed on this machine, so tests cannot run in a sandbox. "
                        "Install Podman (podman.io), or run the recommended command yourself.", status=501)
    started = time.perf_counter()
    name = f"cga-{uuid.uuid4().hex[:10]}"
    with tempfile.TemporaryDirectory(prefix="cga-tests-") as tmp:
        code, out = Path(tmp) / "code", Path(tmp) / "out"
        out.mkdir()
        checkout_copy(access, rev, code)
        nodeids = validate_nodeids(nodeids, code)
        volume = f"{name}-venv"
        install, test = build_commands(podman, settings.test_sandbox_image, code, out, volume, name, nodeids)
        limit = settings.test_sandbox_timeout_seconds
        try:
            runner([podman, "volume", "create", volume], capture_output=True, text=True, timeout=60)
            setup = runner(install, capture_output=True, text=True, timeout=limit)
            if setup.returncode != 0:
                return {"status": "setup-failed", "seconds": round(time.perf_counter() - started, 1),
                        "output": (setup.stdout + setup.stderr)[-4000:], "tests": []}
            try:
                done = runner(test, capture_output=True, text=True, timeout=limit)
                status = "passed" if done.returncode == 0 else "failed" if done.returncode == 1 else f"exit {done.returncode}"
                output = (done.stdout + done.stderr)[-4000:]
            except subprocess.TimeoutExpired:
                runner([podman, "rm", "-f", f"{name}-test"], capture_output=True, text=True, timeout=60)
                status, output = "timeout", f"Stopped after {limit} s."
            results = parse_junit(out / "report.xml")
        finally:
            runner([podman, "volume", "rm", "-f", volume], capture_output=True, text=True, timeout=60)
    counts = {k: sum(1 for r in results if r["outcome"] == k) for k in ("passed", "failed", "error", "skipped")}
    return {"status": status, "seconds": round(time.perf_counter() - started, 1), "counts": counts,
            "tests": results, "output": output, "network": "none", "image": settings.test_sandbox_image}
