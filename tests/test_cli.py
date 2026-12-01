"""Phase 9: command-line analysis for CI and pull requests."""

import json

from analyzer.cli import MARKER, main
from tests.test_codeguard_api import project  # noqa: F401  (fixture)


def test_cli_markdown_json_and_fail_on(project, tmp_path, capsys):  # noqa: F811
    repo, c1, c2, c3 = project
    md = tmp_path / "r.md"
    assert main(["--repo", str(repo), "--head", c2, "--format", "markdown", "--output", str(md)]) == 0
    text = md.read_text(encoding="utf-8")
    assert text.startswith(MARKER) and "CodeGuard AI:" in text and "`helper` (modified)" in text
    assert "tests/test_core.py::test_compute" in text

    out = tmp_path / "r.json"
    assert main(["--repo", str(repo), "--head", c3, "--format", "json", "--output", str(out), "--fail-on", "high"]) == 2
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["risk"]["level"] == "high" and data["changes"]["functions"][0]["qualname"] == "register"

    assert main(["--repo", str(repo), "--base", c1, "--head", c3]) == 0
    assert "risk" in capsys.readouterr().out
    assert main(["--repo", str(repo), "--head", "no-such-rev"]) == 1
    assert main(["--repo", str(repo), "--head", "WORKING", "--fail-on", "never"]) == 0
