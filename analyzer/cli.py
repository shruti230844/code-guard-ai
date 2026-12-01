"""CodeGuard AI from the command line (CI, pre-push hooks): analyse a change without a server.

    python -m analyzer.cli --base origin/main --head HEAD --format markdown --output report.md --fail-on high
    python -m analyzer.cli --head WORKING            # uncommitted changes in the current folder

Exit code: 0 normally; 2 when the risk is at or above --fail-on (high / medium); 1 on errors.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

MARKER = "<!-- codeguard-ai-report -->"
_LEVEL = {"low": 0, "medium": 1, "high": 2}


def markdown(result: dict[str, Any], title: str, link: str | None = None, limit: int = 20) -> str:
    ch, imp, risk, tests = result["changes"], result["impact"], result["risk"], result["tests"]
    s, st = imp["summary"], ch["stats"]
    badge = {"high": "🔴 HIGH", "medium": "🟠 MEDIUM", "low": "🟢 LOW"}[risk["level"]]
    out = [MARKER, f"## CodeGuard AI: {badge} risk ({risk['score']}/100, confidence {round(risk['confidence'] * 100)}%)", "",
           f"**{title}**: {st['files']} files (+{st['added_lines']} / −{st['removed_lines']}), "
           f"{st['functions']} functions changed → **{s['code']} functions affected** ({s['direct']} directly), "
           f"**{s['tests']} tests** reach the change.", "", f"_{risk['summary']}_", ""]
    if risk["factors"]:
        out += ["| Factor | Points | Basis | Evidence |", "|---|---:|---|---|"]
        for f in risk["factors"]:
            ev = "<br>".join(e.replace("|", "\\|") for e in f["evidence"][:3])
            out.append(f"| {f['title']} | +{f['points']} | {f['basis']} | {ev} |")
        out.append("")
    if ch["functions"]:
        out += ["<details><summary>Changed functions</summary>", ""]
        out += [f"- `{f['qualname']}` ({f['status']}) in `{f['file']}`" + (
            f": signature `{f.get('signature_before')}` → `{f.get('signature')}`" if f.get("signature_changed") else "")
            for f in ch["functions"][:limit]]
        out += ["", "</details>", ""]
    if imp["affected"]:
        out += [f"<details><summary>Affected functions ({len(imp['affected'])})</summary>", ""]
        for r in imp["affected"][:limit]:
            out.append(f"- depth {r['depth']}: `{r['qualname']}` in `{r['file']}`, {r['relation']} `{r['via_name']}`"
                       + (" _(matched by name)_" if r["confidence"] != "certain" else ""))
        if len(imp["affected"]) > limit:
            out.append(f"- … and {len(imp['affected']) - limit} more")
        out += ["", "</details>", ""]
    if tests["tests"]:
        out += [f"<details><summary>Tests to run ({len(tests['tests'])})</summary>", ""]
        out += [f"- [{t['basis']}] `{t['nodeid']}`: {t['reason']}" for t in tests["tests"][:limit]]
        out += ["", *[f"```\n{c['command']}\n```" for c in tests["commands"]], "</details>", ""]
    else:
        out += ["⚠️ No test reaches the changed code.", ""]
    out.append("<sub>Static analysis by CodeGuard AI: 'matched by name' and 'inferred' items are predictions, not verified facts."
               + (f" [Open the dashboard]({link})" if link else "") + "</sub>")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    from analyzer.engine import analyze_change
    from analyzer.repo import RepoAccess, RepoError

    p = argparse.ArgumentParser(prog="codeguard", description="CodeGuard AI change impact analysis")
    p.add_argument("--repo", type=Path, default=Path("."))
    p.add_argument("--base", default=None, help="older revision (default: parent of head); a branch uses the merge base")
    p.add_argument("--head", default=None, help="newer revision (default: HEAD), or WORKING for uncommitted changes")
    p.add_argument("--depth", type=int, default=3)
    p.add_argument("--format", choices=["markdown", "json", "text"], default="text")
    p.add_argument("--output", type=Path, default=None)
    p.add_argument("--fail-on", choices=["high", "medium", "never"], default="never")
    p.add_argument("--title", default=None)
    args = p.parse_args(argv)
    try:
        result = analyze_change(RepoAccess(args.repo), args.base, args.head, max(1, min(6, args.depth)))
    except RepoError as error:
        print(f"codeguard: {error}", file=sys.stderr)
        return 1
    labels = result["changes"]["labels"]
    title = args.title or f"{labels['base']} → {labels['head']}"
    if args.format == "json":
        text = json.dumps({"title": title, **result}, indent=2, default=str)
    elif args.format == "markdown":
        text = markdown(result, title)
    else:
        r, s = result["risk"], result["impact"]["summary"]
        text = (f"{title}: {r['level'].upper()} risk {r['score']}/100 (confidence {r['confidence']}); "
                f"{result['changes']['stats']['functions']} functions changed, {s['code']} affected, {s['tests']} tests.\n"
                + "\n".join(f"  +{f['points']:>4} {f['title']} [{f['basis']}]" for f in r["factors"])
                + ("\n" + "\n".join(c["command"] for c in result["tests"]["commands"]) if result["tests"]["commands"] else ""))
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    if args.fail_on != "never" and _LEVEL[result["risk"]["level"]] >= _LEVEL[args.fail_on]:
        print(f"codeguard: risk {result['risk']['level']} is at or above --fail-on {args.fail_on}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
