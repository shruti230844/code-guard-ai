"""Export an analysis as a JSON document or a PDF report (fpdf2)."""

from __future__ import annotations

import re
from typing import Any

from fpdf import FPDF

_REPLACE = {"→": "->", "←": "<-", "−": "-", "–": "-", "—": "-", "…": "...", "“": '"', "”": '"', "‘": "'", "’": "'", "·": "-", "•": "-", "×": "x"}


def to_json(record: dict[str, Any]) -> dict[str, Any]:
    r = record["result"]
    return {
        "tool": "CodeGuard AI",
        "format": "codeguard.analysis/v1",
        "id": record["id"],
        "repository": record["repository"],
        "kind": record["kind"],
        "title": record["title"],
        "base": record.get("base"),
        "head": record.get("head"),
        "created_at": record["created_at"],
        "duration_ms": record["duration_ms"],
        "risk": r.get("risk"),
        "changes": r.get("changes") or {"what_if": {"target": r.get("target"), "change": r.get("change"), "new_code": r.get("new_code")}},
        "impact": r.get("impact"),
        "tests": r.get("tests"),
        "test_runs": r.get("test_runs", []),
        "explanation": r.get("explanation"),
    }


def _t(text: Any) -> str:
    """The PDF core fonts are Latin-1: map common symbols and drop anything else that cannot be encoded."""
    s = str(text if text is not None else "")
    for a, b in _REPLACE.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


class _Report(FPDF):
    title_text = ""

    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(15, 159, 117)
        self.cell(0, 6, "CodeGuard AI", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(220, 226, 228)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(130, 140, 145)
        self.cell(0, 6, _t(f"{self.title_text}  -  page {self.page_no()}"), align="R")


def to_pdf(record: dict[str, Any]) -> bytes:
    r = record["result"]
    pdf = _Report(format="A4")
    pdf.title_text = record["title"]
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.set_margins(16, 14, 16)
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    def h1(text):
        pdf.set_font("Helvetica", "B", 17)
        pdf.set_text_color(13, 27, 30)
        pdf.multi_cell(width, 8, _t(text), new_x="LMARGIN", new_y="NEXT")

    def h2(text):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(13, 27, 30)
        pdf.cell(width, 7, _t(text), new_x="LMARGIN", new_y="NEXT")

    def para(text, size=9.5, color=(60, 72, 76), mono=False):
        pdf.set_font("Courier" if mono else "Helvetica", "", size)
        pdf.set_text_color(*color)
        pdf.multi_cell(width, 4.8, _t(text), new_x="LMARGIN", new_y="NEXT")

    def bullet(text):
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(60, 72, 76)
        pdf.set_x(pdf.l_margin + 3)
        pdf.multi_cell(width - 3, 4.6, _t(f"- {text}"), new_x="LMARGIN", new_y="NEXT")

    h1(record["title"])
    para(f"Repository {record['repository']}  |  {record['kind']} analysis {record['id']}  |  {record['created_at']} UTC"
         + (f"  |  {record['base'][:7]} -> {str(record['head'])[:7]}" if record.get("base") and record.get("head") else ""), 8.5, (110, 120, 124))
    risk = r.get("risk") or {}
    if risk:
        h2(f"Risk: {risk['level'].upper()}  ({risk['score']}/100, confidence {round(risk['confidence'] * 100)}%)")
        para(risk.get("summary", ""))
        for note in risk.get("notes", []):
            para(note, 8.5)
        for f in risk.get("factors", []):
            pdf.ln(1)
            para(f"+{f['points']}  {f['title']}  [{f['basis']}]", 9.5, (13, 27, 30))
            para(f["detail"], 9)
            for e in f["evidence"][:5]:
                bullet(e)

    if r.get("changes"):
        ch = r["changes"]
        st = ch["stats"]
        h2("What changed")
        para(f"{st['files']} files (+{st['added_lines']} / -{st['removed_lines']} lines), {st['functions']} functions changed.")
        for f in ch["functions"][:40]:
            sig = f"  ({f.get('signature_before')} -> {f.get('signature')})" if f.get("signature_changed") else ""
            bullet(f"{f['status']}: {f['qualname']}  ({f['file']}){sig}")
    elif r.get("target"):
        t = r["target"]
        h2("Hypothetical change")
        para(f"{r['change']} {t['qualname']} in {t['file']}")
        for cid, c in list(r.get("call_checks", {}).items())[:20]:
            bullet(f"{cid}: {'BREAKS' if c['breaks'] else 'compatible'} {'; '.join(c['problems'][:2])}")

    imp = r.get("impact") or {}
    s = imp.get("summary", {})
    h2("Impact")
    para(f"{s.get('direct', 0)} direct callers, {s.get('code', 0)} affected functions in {s.get('files', 0)} files, "
         f"{s.get('tests', 0)} tests; {s.get('possible', 0)} links matched by name only (inferred).")
    for a in imp.get("affected", [])[:60]:
        bullet(f"depth {a['depth']} [{a.get('risk', '-')}, {a['confidence']}] {a['qualname']} ({a['file']}:{a['start_line']}) {a['relation']} {a['via_name']}")
    if len(imp.get("affected", [])) > 60:
        para(f"... {len(imp['affected']) - 60} more in the JSON export.", 8.5)

    tests = (r.get("tests") or {}).get("tests", [])
    h2(f"Recommended tests ({len(tests)})")
    for t in tests[:40]:
        bullet(f"[{t['basis']}] {t['nodeid']}: {t['reason']}")
    for c in (r.get("tests") or {}).get("commands", []):
        para(c["command"], 8, (40, 50, 54), mono=True)
    for run in r.get("test_runs", [])[:3]:
        c = run.get("counts", {})
        para(f"Sandbox run {run.get('ran_at', '')}: {run['status']} - {c.get('passed', 0)} passed, {c.get('failed', 0)} failed, {c.get('error', 0)} errors", 9)

    ex = r.get("explanation")
    if ex:
        h2(f"AI explanation ({ex['model']})")
        for line in ex["markdown"].splitlines():
            if line.startswith("#"):
                pdf.ln(1)
                para(re.sub(r"^#+\s*", "", line), 10, (13, 27, 30))
            elif line.strip():
                para(re.sub(r"\*\*(.+?)\*\*", r"\1", line.lstrip("-* ").strip()) if line.lstrip().startswith(("-", "*")) else re.sub(r"\*\*(.+?)\*\*", r"\1", line))
        para(f"Grounding: {ex['grounding']}. Citations used: {', '.join(ex['citations']['used']) or 'none'}"
             + (f"; unknown: {', '.join(ex['citations']['unknown'])}" if ex["citations"]["unknown"] else ""), 8, (110, 120, 124))
    pdf.ln(4)
    para("Generated by CodeGuard AI. Static analysis finds direct calls, references, imports and class membership; "
         "'possible' links are matched by name only. Dynamic calls (reflection, string dispatch) cannot be seen.", 7.5, (130, 140, 145))
    return bytes(pdf.output())
