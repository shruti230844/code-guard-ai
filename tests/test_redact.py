import base64

from backend import jobs
from backend.redact import git_auth_args, redact
from database.db import get_db

FAKE = "github_pat_" + "A1b2C3d4E5" * 4


def test_redact_removes_tokens_and_auth_headers():
    text = f"Command ['git', '-c', 'http.extraheader=AUTHORIZATION: bearer {FAKE}', 'clone'] and ghp_{'x' * 36}"
    out = redact(text)
    assert FAKE not in out and "ghp_" not in out
    assert "AUTHORIZATION: bearer [redacted]" in out
    assert redact("AUTHORIZATION: basic eDphYmM=") == "AUTHORIZATION: basic [redacted]"
    assert redact("nothing secret here") == "nothing secret here"
    assert redact(out) == out  # running it again changes nothing


def test_git_auth_uses_basic_auth():
    assert git_auth_args("") == []
    flag, value = git_auth_args(FAKE)
    assert flag == "-c" and value.startswith("http.extraheader=AUTHORIZATION: basic ")
    assert base64.b64decode(value.rsplit(" ", 1)[1]).decode() == f"x-access-token:{FAKE}"


def test_failed_job_never_stores_the_token(monkeypatch):
    class Boom:
        def full_index(self):
            raise RuntimeError(f"git clone failed: AUTHORIZATION: bearer {FAKE}")

    monkeypatch.setattr(jobs, "indexer_factory", lambda *a: Boom())
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    db = get_db()
    job_id = db.create_job("full", "manual")
    jobs.run_job(job_id, "full", retries=0)
    job = next(j for j in db._jobs(50) if j["id"] == job_id)
    assert job["status"] == "failed" and FAKE not in job["error"] and "[redacted]" in job["error"]
