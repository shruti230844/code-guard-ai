"""Tests for v2 chunkers and incremental indexing (uses a real temporary git repo)."""

import subprocess
from pathlib import Path

import pytest

from backend.config import get_settings
from database.db import get_db
from ingestion.chunkers import chunk_file, commit_chunks, should_index
from ingestion.indexer import GitRepo, KnowledgeIndexer
from tests.fakes import FakeCollection, fake_embed

PY_SOURCE = '''import os

LIMIT = 3


def login(user, password):
    """Check credentials."""
    return user == "admin" and password == os.environ["PW"]


class Mailer:
    def send(self, to):
        return f"sent to {to}"
'''


def test_python_chunks_have_symbols_and_line_ranges():
    chunks = chunk_file("app/auth.py", PY_SOURCE, "acme/app", "deadbeef")
    by_symbol = {c.metadata.get("symbol"): c for c in chunks}
    assert by_symbol["login"].metadata["start_line"] == 6
    assert by_symbol["login"].metadata["end_line"] == 8
    assert by_symbol["Mailer"].metadata["source_type"] == "code"
    assert "<module>" in by_symbol  # imports / constants are not lost
    assert all(c.metadata["commit_sha"] == "deadbeef" for c in chunks)


def test_markdown_and_config_classification():
    md = chunk_file("README.md", "# Title\nintro\n## Setup\nrun it\n", "acme/app", "x")
    assert {c.metadata["source_type"] for c in md} == {"doc"}
    assert [c.metadata.get("symbol") for c in md] == ["Title", "Setup"]
    cfg = chunk_file("compose.yaml", "services:\n  api: {}\n", "acme/app", "x")
    assert cfg[0].metadata["source_type"] == "config"


def test_should_index_skips_vendor_and_binaries():
    assert should_index("src/app.py")
    assert not should_index("node_modules/x/index.js")
    assert not should_index("image.png")
    assert not should_index("src/huge.py", size=10_000_000)


def test_commit_chunks_one_per_file():
    chunks = commit_chunks("acme/app", "abc", "Asha", "2026-01-01", "Fix login\n\nbody", [("a.py", "+x"), ("b.py", "-y")])
    assert [c.metadata["file_path"] for c in chunks] == ["a.py", "b.py"]
    assert chunks[0].metadata["message"] == "Fix login"


# --------------------------------------------------------------- incremental
def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "target"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.com")
    git(path, "config", "user.name", "Tester")
    (path / "auth.py").write_text(PY_SOURCE)
    (path / "utils.py").write_text("def helper():\n    return 1\n")
    (path / "README.md").write_text("# Demo\nA demo repo.\n")
    git(path, "add", ".")
    git(path, "commit", "-q", "-m", "Initial commit")
    return path


class CountingEmbedder:
    def __init__(self):
        self.texts = []

    def __call__(self, texts):
        self.texts.extend(texts)
        return [fake_embed(t) for t in texts]


def make_indexer(repo_path):
    collection = FakeCollection()
    embedder = CountingEmbedder()
    indexer = KnowledgeIndexer(get_settings(), collection, embedder, get_db(), github=None, repo=GitRepo(repo_path))
    return indexer, collection, embedder


def paths(collection, source_types=("code", "doc", "config")):
    return {r["metadata"]["file_path"] for r in collection.rows.values() if r["metadata"]["source_type"] in source_types}


def test_full_then_incremental_only_touches_changed_files(repo):
    indexer, collection, embedder = make_indexer(repo)
    full = indexer.full_index(sync=False)
    assert full["mode"] == "full" and paths(collection) == {"auth.py", "utils.py", "README.md"}
    assert get_db().get_repo_state("acme/app")["last_indexed_sha"] == git(repo, "rev-parse", "HEAD").strip()

    # change one file, delete one, rename one
    (repo / "utils.py").write_text("def helper():\n    return 2  # changed\n")
    git(repo, "mv", "README.md", "GUIDE.md")
    git(repo, "commit", "-qam", "Change helper return value and rename docs")
    embedder.texts.clear()

    result = indexer.incremental_index(sync=False)
    assert result["mode"] == "incremental"
    assert result["modified"] == 1 and result["renamed"] == 1
    assert paths(collection) == {"auth.py", "utils.py", "GUIDE.md"}
    embedded_files = {t.split("\n")[0] for t in embedder.texts if t.startswith("File:")}
    assert not any("auth.py" in f for f in embedded_files)  # untouched file not re-embedded
    commit_rows = [r for r in collection.rows.values() if r["metadata"]["source_type"] == "commit"]
    assert any("Change helper" in r["metadata"]["message"] for r in commit_rows)

    git(repo, "rm", "-q", "utils.py")
    git(repo, "commit", "-qm", "Remove utils")
    result = indexer.incremental_index(sync=False)
    assert result["deleted"] == 1 and "utils.py" not in paths(collection)


def test_incremental_without_changes_embeds_nothing(repo):
    indexer, _, embedder = make_indexer(repo)
    indexer.full_index(sync=False)
    embedder.texts.clear()
    result = indexer.incremental_index(sync=False)
    assert result["embedded"] == 0 and embedder.texts == []


def test_incremental_falls_back_to_full_when_never_indexed(repo):
    indexer, _, _ = make_indexer(repo)
    assert indexer.incremental_index(sync=False)["mode"] == "full"


def test_modified_file_reembeds_only_changed_functions(repo):
    indexer, collection, embedder = make_indexer(repo)
    indexer.full_index(sync=False)
    (repo / "auth.py").write_text(PY_SOURCE + "\n\ndef logout(user):\n    return None\n")
    git(repo, "commit", "-qam", "Add logout")
    embedder.texts.clear()
    indexer.incremental_index(sync=False)
    file_texts = [t for t in embedder.texts if t.startswith("File: auth.py")]
    assert len(file_texts) == 1 and "logout" in file_texts[0]
    symbols = {r["metadata"].get("symbol") for r in collection.rows.values() if r["metadata"].get("file_path") == "auth.py" and r["metadata"]["source_type"] == "code"}
    assert {"login", "Mailer", "logout"} <= symbols
