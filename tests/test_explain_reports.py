"""Phase 8: LLM explanations (grounded, cited) and JSON/PDF reports."""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from llm.explain import build_facts
from rag import llm
from tests.test_codeguard_api import _register, client, project  # noqa: F401  (fixture)

REPORT = ("## Summary\nhelper() now returns 40 + 1 [F].\n## What could break and why\ncompute [F] and Engine.run [F].\n"
          "## Possible logical regressions\nPossibly none [E9].\n## Tests to run first\ntest_compute [F]\n## Recommendation\nMerge.")


class Boom(GenericFakeChatModel):
    def invoke(self, *_a, **_k):
        raise TimeoutError("provider down")


def test_explanation_is_grounded_cached_and_checked(project):  # noqa: F811
    repo, _c1, c2, c3 = project
    name = _register(repo)
    record = client.post("/analyze", json={"repository": name, "head": c2}).json()
    facts, query = build_facts(client.get(f"/analysis/{record['id']}").json(), None)
    assert "Changed: modified function helper in pkg/core.py" in facts and "Recommended test (verified)" in facts
    assert query == "helper"

    llm.set_chat_model(GenericFakeChatModel(messages=iter([REPORT, REPORT])))
    first = client.post(f"/analysis/{record['id']}/explain")
    assert first.status_code == 200, first.text
    ex = first.json()
    assert ex["markdown"].startswith("## Summary") and ex["citations"]["facts_cited"]
    assert ex["citations"]["unknown"] == ["E9"]  # cited a source that was not retrieved: reported, not hidden
    assert client.post(f"/analysis/{record['id']}/explain").json()["generated_at"] == ex["generated_at"]  # cached
    assert client.get(f"/analysis/{record['id']}").json()["result"]["explanation"]["markdown"] == ex["markdown"]

    llm.set_chat_model(Boom(messages=iter([])))
    failed = client.post(f"/analysis/{record['id']}/explain", params={"refresh": True})
    assert failed.status_code == 503 and "could not be reached" in failed.json()["detail"]

    whatif = client.post("/what-if", json={"repository": name, "function": "compute", "new_code": "def compute(x, y):\n    return x\n"}).json()
    wfacts, _q = build_facts(client.get(f"/analysis/{whatif['id']}").json(), None)
    assert "Hypothetical change: signature of function compute" in wfacts and "BREAKS" in wfacts and "Proposed new code" in wfacts
    deleted = client.post("/analyze", json={"repository": name, "head": c3}).json()
    assert "Risk factor (verified): Removed code is still called" in build_facts(client.get(f"/analysis/{deleted['id']}").json(), None)[0]


def test_json_and_pdf_reports(project):  # noqa: F811
    repo, *_ = project
    name = _register(repo)
    record = client.post("/analyze", json={"repository": name, "head": "WORKING"}).json()
    js = client.get(f"/analysis/{record['id']}/report.json")
    assert js.status_code == 200 and "attachment" in js.headers["content-disposition"]
    body = js.json()
    assert body["tool"] == "CodeGuard AI" and body["format"] == "codeguard.analysis/v1" and body["risk"]["level"]
    pdf = client.get(f"/analysis/{record['id']}/report.pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 1500
    whatif = client.post("/what-if", json={"repository": name, "function": "helper", "change": "delete"}).json()
    assert client.get(f"/analysis/{whatif['id']}/report.pdf").content.startswith(b"%PDF")
    assert client.get("/analysis/nope/report.pdf").status_code == 404
