"""Multi-repository support: registry, validation, isolation of answers, webhooks and jobs."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import jobs, repositories
from backend.config import get_settings
from backend.main import app
from backend.repositories import RepositoryError, collection_name, parse_repository
from backend.routes.webhook_routes import sign
from database.db import get_db
from ingestion.indexer import KnowledgeIndexer
from rag import hybrid_v2, store
from tests.fakes import FakeCollection, fake_embed_query

client = TestClient(app)
WIDGET_ROWS = [
    (
        "file:render.py:1-3:aa",
        "def render_widget(canvas):\n    # draws the widget on a canvas with anti-aliasing\n    return canvas.draw()",
        {"source_type": "code", "repository": "octo/Widget", "file_path": "render.py", "start_line": 1, "end_line": 3},
    ),
    (
        "commit:fff999:summary",
        "Commit fff999\nMessage: Enable anti-aliasing in render_widget because edges looked jagged",
        {"source_type": "commit", "repository": "octo/Widget", "commit_sha": "fff9990000", "author": "Lin",
         "date": "2026-03-01", "message": "Enable anti-aliasing in render_widget because edges looked jagged"},
    ),
]


class RecordingIndexer:
    calls: list = []

    def __init__(self, repository=None):
        self.repository = repository

    def full_index(self):
        RecordingIndexer.calls.append(("full", self.repository))
        return {"mode": "full"}

    def incremental_index(self):
        RecordingIndexer.calls.append(("incremental", self.repository))
        return {"mode": "incremental"}

    def refresh_github_item(self, number):
        RecordingIndexer.calls.append(("item", self.repository, number))
        return {"mode": "github_item"}


@pytest.fixture(autouse=True)
def recording_indexer(fake_store):
    RecordingIndexer.calls = []
    jobs.indexer_factory = RecordingIndexer
    yield
    jobs.indexer_factory = None


@pytest.fixture
def github_ok(monkeypatch):
    seen = {}

    def lookup(full_name, token):
        seen["args"] = (full_name, token)
        return {"full_name": "octo/Widget", "default_branch": "dev", "private": True}

    monkeypatch.setattr(repositories, "lookup_github", lookup)
    return seen


@pytest.fixture
def widget_repo(github_ok):
    """octo/Widget added, with its own (fake) collection and searcher."""
    target = repositories.add_repository("octo/widget")
    collection = FakeCollection()
    collection.upsert(ids=[r[0] for r in WIDGET_ROWS], documents=[r[1] for r in WIDGET_ROWS],
                      metadatas=[r[2] for r in WIDGET_ROWS])
    store.set_collection(collection, target.collection)
    hybrid_v2.set_searcher(hybrid_v2.HybridSearcher(collection, fake_embed_query), target.collection)
    return target


# ----------------------------------------------------------- parsing / naming
@pytest.mark.parametrize(
    "text",
    ["octo/Widget", " octo/Widget ", "https://github.com/octo/Widget", "github.com/octo/Widget.git",
     "https://www.github.com/octo/Widget/", "octo/Widget.git"],
)
def test_parse_repository_accepts_names_and_urls(text):
    assert parse_repository(text) == "octo/Widget"


@pytest.mark.parametrize(
    "text", ["", "octo", "octo/", "/Widget", "octo/../x", "octo/a b", "-octo/w", "https://gitlab.com/octo/w",
             "octo/w; rm -rf /", "a/b/c"],
)
def test_parse_repository_rejects_bad_input(text):
    with pytest.raises(RepositoryError):
        parse_repository(text)


def test_collection_names_are_unique_short_and_never_the_primary():
    a, b = collection_name("octo/Widget"), collection_name("octo/Widget-2")
    long = collection_name("o" * 39 + "/" + "r" * 100)
    assert a != b and a != get_settings().chroma_collection
    assert all(3 <= len(n) <= 63 for n in (a, b, long))
    assert collection_name("OCTO/widget") == a  # GitHub names are case-insensitive


def test_lookup_github_explains_private_repos_without_leaking_the_token(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(404))
    with pytest.raises(RepositoryError) as anonymous:
        repositories.lookup_github("octo/secret", "")
    assert anonymous.value.status == 404 and "GITHUB_TOKEN" in str(anonymous.value)
    with pytest.raises(RepositoryError) as with_token:
        repositories.lookup_github("octo/secret", "tok-123456")
    assert "tok-123456" not in str(with_token.value)


# ------------------------------------------------------------ add / list / remove
def test_add_repository_registers_it_and_starts_a_full_index(github_ok):
    response = client.post("/api/repos", json={"repository": "https://github.com/octo/widget"})
    assert response.status_code == 202
    body = response.json()
    # GitHub's canonical spelling and default branch are used
    assert body["repository"] == "octo/Widget" and body["branch"] == "dev" and body["private"] is True
    assert RecordingIndexer.calls == [("full", "octo/Widget")]
    listed = client.get("/api/repos").json()["repositories"]
    assert [(r["repository"], r["primary"]) for r in listed] == [("acme/app", True), ("octo/Widget", False)]
    assert listed[1]["last_job"]["status"] == "succeeded"


def test_add_repository_rejects_duplicates_bad_names_and_bad_branches(github_ok):
    assert client.post("/api/repos", json={"repository": "octo/Widget"}).status_code == 202
    assert client.post("/api/repos", json={"repository": "OCTO/widget"}).status_code == 409
    assert client.post("/api/repos", json={"repository": "acme/app"}).status_code == 409  # the primary
    assert client.post("/api/repos", json={"repository": "not a repo"}).status_code == 400
    bad_branch = client.post("/api/repos", json={"repository": "octo/other", "branch": "--upload-pack=x"})
    assert bad_branch.status_code == 400


def test_add_repository_reports_github_errors(monkeypatch):
    def missing(full_name, token):
        raise RepositoryError(f"{full_name} was not found or is not accessible", status=404)

    monkeypatch.setattr(repositories, "lookup_github", missing)
    response = client.post("/api/repos", json={"repository": "octo/private-thing"})
    assert response.status_code == 404 and "not accessible" in response.json()["detail"]
    assert get_db().list_repositories() == [] and RecordingIndexer.calls == []


def test_remove_repository_drops_its_collection_but_never_the_primary(widget_repo, monkeypatch):
    dropped = []
    monkeypatch.setattr(store, "delete_collection", dropped.append)
    assert client.delete("/api/repos/acme/app").status_code == 400
    assert client.delete("/api/repos/octo/Widget").json() == {"status": "removed", "repository": "octo/Widget"}
    assert dropped == [widget_repo.collection]
    assert client.delete("/api/repos/octo/Widget").status_code == 404
    assert [r["repository"] for r in client.get("/api/repos").json()["repositories"]] == ["acme/app"]


# ---------------------------------------------------------------- answers
def test_answers_use_only_the_selected_repository(widget_repo, fake_llm):
    fake_llm("render_widget enables anti-aliasing because edges looked jagged [E1].")
    widget = client.post("/api/chat", json={"question": "Why does render_widget use anti-aliasing?",
                                            "repository": "octo/widget"}).json()
    assert widget["repository"] == "octo/Widget"
    assert widget["evidence"] and {e["repository"] for e in widget["evidence"]} == {"octo/Widget"}

    primary = client.post("/api/chat", json={"question": "Why was password hashing changed?"}).json()
    assert primary["repository"] == "acme/app"
    assert {e["repository"] for e in primary["evidence"]} == {"acme/app"}


def test_answer_cache_is_separate_per_repository(widget_repo, fake_llm):
    fake_llm()
    question = {"question": "Why was password hashing changed?"}
    assert client.post("/api/chat", json=question).json()["cache_hit"] is False
    assert client.post("/api/chat", json=question).json()["cache_hit"] is True
    other = client.post("/api/chat", json={**question, "repository": "octo/Widget"}).json()
    assert other["cache_hit"] is False and other["repository"] == "octo/Widget"


def test_unknown_repository_is_a_404_for_chat_stream_and_kb(fake_llm):
    fake_llm()
    for response in (
        client.post("/api/chat", json={"question": "hi", "repository": "nobody/none"}),
        client.post("/api/chat/stream", json={"question": "hi", "repository": "nobody/none"}),
        client.get("/api/kb/status", params={"repository": "nobody/none"}),
        client.get("/api/commits", params={"repository": "nobody/none"}),
    ):
        assert response.status_code == 404


def test_commit_log_overview_reads_the_selected_repository(widget_repo, fake_llm):
    fake_llm("There is 1 commit [E1].")
    answer = client.post("/api/chat", json={"question": "How many commits does the repository have?",
                                            "repository": "octo/Widget"}).json()
    log = next(e for e in answer["evidence"] if e["source_type"] == "commit_log")
    assert log["repository"] == "octo/Widget" and "fff9990" in log["text"] and "abc1234" not in log["text"]


def test_kb_status_and_commits_per_repository(widget_repo):
    assert client.post("/api/kb/reindex", params={"repository": "octo/Widget"}).status_code == 202
    status = client.get("/api/kb/status", params={"repository": "octo/Widget"}).json()
    assert status["repository"] == "octo/Widget" and status["branch"] == "dev" and status["primary"] is False
    assert [j["detail"].get("repository") for j in status["jobs"]] == ["octo/Widget"]
    assert client.get("/api/kb/status", params={"repository": "acme/app"}).json()["jobs"] == []
    commits = client.get("/api/commits", params={"repository": "octo/Widget"}).json()
    assert commits["repository"] == "octo/Widget" and [c["sha"] for c in commits["commits"]] == ["fff9990000"]


def test_kb_status_reports_chunk_composition_per_repository(widget_repo):
    primary = client.get("/api/kb/status").json()["composition"]
    assert primary == {"code": 1, "commit": 1, "github_issue": 1, "github_pull_request": 1, "doc": 1}
    widget = client.get("/api/kb/status", params={"repository": "octo/Widget"}).json()["composition"]
    assert widget == {"code": 1, "commit": 1}


def test_evaluation_endpoint_serves_the_measured_summaries():
    data = client.get("/api/evaluation").json()
    assert set(data["summaries"]) == {"step6", "q60", "history_demo"}
    for summary in data["summaries"].values():  # each one names the result file it came from
        assert summary is None or summary["file"].endswith(".json")


# ---------------------------------------------------------------- webhooks
def _push(repo, ref, delivery):
    body = json.dumps({"ref": ref, "after": "abc", "repository": {"full_name": repo}}).encode()
    headers = {"X-GitHub-Event": "push", "X-GitHub-Delivery": delivery,
               "X-Hub-Signature-256": sign("gh-secret", body), "Content-Type": "application/json"}
    return client.post("/api/webhooks/github", content=body, headers=headers).json()


def test_webhooks_route_to_the_matching_repository_and_branch(widget_repo):
    assert _push("octo/widget", "refs/heads/main", "w-1")["status"] == "ignored"  # its branch is dev
    assert _push("octo/widget", "refs/heads/dev", "w-2")["status"] == "queued"
    assert _push("acme/app", "refs/heads/main", "p-1")["status"] == "queued"
    assert _push("someone/else", "refs/heads/main", "x-1")["status"] == "ignored"
    assert RecordingIndexer.calls == [("incremental", "octo/Widget"), ("incremental", None)]


# ---------------------------------------------------------------- indexer
def test_indexer_for_an_added_repository_uses_its_own_clone_branch_and_state(widget_repo):
    collection = FakeCollection()
    indexer = KnowledgeIndexer(get_settings(), collection, lambda texts: [], get_db(),
                               repository=widget_repo.full_name, branch=widget_repo.branch)
    assert indexer.repository == "octo/Widget" and indexer.branch == "dev"
    assert indexer.repo.path.name == "octo__Widget"
    indexer._finish("f" * 40, {})
    assert get_db().get_repo_state("octo/Widget")["branch"] == "dev"
    assert get_db().get_repo_state("acme/app") is None
