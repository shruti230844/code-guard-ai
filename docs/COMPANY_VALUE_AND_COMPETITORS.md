# How this project helps companies — value case and competitor comparison

> This answers the professor's question "How will your project help companies?"
> Rule: every external figure below has a source. Every claim about *our* product must come from our own measured results in `evaluation/results/`.
> **All external facts were re-checked on 2026-11-29**, mostly on the vendors' own pages. These tools change fast, so check prices again just before presenting.
> **Our measured results**, from `evaluation/results/` on a Windows 11 laptop:
> - Gemini v2: full answer **1.41 s P50**, citations valid **100%**.
> - **95%** expected-source hit on 60 author-verified questions.
> - Incremental update after a real commit: **2 chunks in 5.06 s**.
>
> See `README.md` and the two reports.

## 1. The problem, with evidence

| Evidence | Source |
|---|---|
| Developers spend **~58% of their time on program comprehension**. Field study of 78 professionals, 3,148 working hours (Xia, Bao, Lo, Xing, Hassan, Li, *IEEE TSE* 44(10), 2018, DOI 10.1109/TSE.2017.2734091). | [Author's copy](https://xin-xia.github.io/publication/TSE17.pdf), [dblp](https://dblp.uni-trier.de/rec/bibtex/journals/tse/XiaBLXHL18) (checked 2026-11-29 from the abstract) |
| **61%** of professional developers spend **more than 30 minutes a day searching** for answers, and about 1 in 4 (25.9%) spend 60+ minutes. **53%** say waiting on answers disrupts their workflow. | [Stack Overflow Developer Survey 2024](https://survey.stackoverflow.co/2024/professional-developers) |
| For **30%** (29.6%), knowledge silos hurt productivity 10+ times a week, and **48.8%** say they answer questions they have already answered before. | same |
| **84%** use or plan to use AI tools, and **46%** actively distrust AI output. Only **33%** trust its accuracy (3.1% highly + 29.6% somewhat); Stack Overflow's own blog rounds this to "29%, down from 40%". | [Stack Overflow Developer Survey 2025, AI](https://survey.stackoverflow.co/2025/ai), [SO blog, 2025-12-29](https://stackoverflow.blog/2025/12/29/developers-remain-willing-but-reluctant-to-use-ai-the-2025-developer-survey-results-are-here/) |

**What this means for the product:** companies already pay for AI coding tools, but developers don't trust the answers. The gap is **trustworthy, evidence-backed answers about *why* code is the way it is**. That is exactly what this platform does: every answer cites the file, line range, commit SHA, PR or issue.

## 2. Company problems → platform features → how we prove it

| Company problem | Feature | Metric we measure (not claim) |
|---|---|---|
| Slow onboarding to unfamiliar code | Repo Q&A with cited evidence; module explanations | Time-to-correct-answer, with vs without the tool (small user study, §5) |
| "Why was this changed?" — knowledge leaves with people | Commit/PR/issue history retrieval, blame-based line provenance | Expected-source hit rate and citation correctness on history questions |
| Slow bug root-cause analysis | Bug investigation: ranked suspect commits with evidence | Seeded-bug benchmark: introducing commit found in top-1 / top-3 |
| Large PRs are slow to review | PR-Agent review + PR history retrieval | Example PRs with review comments |
| Docs go stale | Knowledge base updated automatically on push/PR via webhooks + Actions | Webhook → searchable latency; update success rate |
| Low test coverage | Qodo Cover test generation in a sandbox with human review | Tests generated / passing / coverage delta |
| Private code can't go to random SaaS | Self-hostable on Podman; local LLM option; login; signed webhooks | Security checks in CI; deployment on our own server |

**Simple ROI model for the presentation.** Fill it with *measured* minutes saved; the inputs below are placeholders:
`monthly value = developers × questions/dev/day × minutes saved/question × working days × loaded cost per minute − (server + LLM API cost)`.

## 3. Competitor comparison

**Checked 2026-11-29 on each vendor's own pages.** Prices in USD unless stated otherwise. Several vendors changed their plans in 2026; re-check before presenting.

| Product | What it does | Price (as published) | Status notes | Source |
|---|---|---|---|---|
| GitHub Copilot | AI coding assistant in the IDE (chat, completions, agent, review) | Free; Pro $10/user/mo; Pro+ $39; Max $100. Business $19 and Enterprise $39 per seat/mo (listed in GitHub Docs) | — | [Plans](https://github.com/features/copilot/plans), [Docs](https://docs.github.com/en/copilot/get-started/plans) |
| Cursor | AI code editor with a codebase index | Free; Plus $8/mo; Premium $30; Super $100; Ultra $200; Teams "$30+/user/mo"; Enterprise custom | There is no longer a plan called "Pro" | [cursor.com/pricing](https://cursor.com/pricing) |
| Claude Code | Agentic coding in the terminal or IDE | In Pro ($20/mo, or $17/mo billed annually), Max ($100/mo; a $200/mo tier also exists), Team (standard seat $25/mo, or $20 annually) and Enterprise; not in Free | — | [claude.com/pricing](https://claude.com/pricing) |
| Sourcegraph (Cody) | Enterprise code search and intelligence | Enterprise "starting at $16K" (annual contract); no Free or Pro tier | **Cody end-of-life on 31 Jan 2027, announced 9 Nov 2026.** Cody Free and Pro were discontinued on 23 Jul 2025 | [Pricing](https://sourcegraph.com/pricing), [Sunsetting Cody](https://sourcegraph.com/blog/sunsetting-cody-future-of-code-intelligence) |
| Unblocked | Organisation-wide context (code, PRs, docs, chat) for Q&A, AI tools and PR review | $29/user/mo billed annually ($35 monthly); Enterprise on request | — | [getunblocked.com/pricing](https://getunblocked.com/pricing) |
| Greptile | AI code review with full-codebase context | Starter free (1 developer, 50 credits/mo); Pro **$1 per credit, no seat fees**; Enterprise custom | Credit-based, not per seat | [greptile.com/pricing](https://www.greptile.com/pricing) |
| DeepWiki (Cognition) | Auto-generated repository wikis and Q&A | Free for public repos; private repos need a Devin account | — | [Cognition blog](https://cognition.com/blog/deepwiki), [Devin docs](https://docs.devin.ai/work-with-devin/deepwiki) |
| Qodo (formerly CodiumAI) | Code review platform (multi-agent review, rules, cross-repo review) | 14-day trial; Pro Team $30/mo plus credits; Enterprise custom | The IDE plugin (Qodo Gen, which did test generation) was **retired 30 Oct 2026**. **Qodo Cover** (used in this project's `test-gen.yml`) is AGPL-3.0 and unmaintained since 2025-06-15, but its repository is not archived | [Pricing](https://www.qodo.ai/pricing/), [IDE docs](https://docs.qodo.ai/qodo-ide), [qodo-cover](https://github.com/qodo-ai/qodo-cover) |
| Aider | Open-source AI pair programmer in the terminal | Free; bring your own model keys | Apache-2.0, actively maintained | [github.com/Aider-AI/aider](https://github.com/Aider-AI/aider) |

### Where this project fits (positioning — keep it honest)
- **Not trying to beat Copilot or Cursor at code completion.** Those write code; we explain code and its history with evidence.
- **Closest commercial analogues are Unblocked and Greptile.** Our differentiators to demonstrate:
  1. **Combines code structure (function/class-level parsing with line ranges) with history (commits, diffs, PRs, issues).** Unblocked's own comparison blog describes it without symbol-level code search; this is not stated on its pricing page, so treat it as reported.
  2. **Shows its evidence:** every claim carries a citation and a verifier pass; uncertainty is shown when evidence is weak. This targets the 29% trust problem.
  3. **Self-hosted on Podman, with a local-LLM option:** source code never has to leave the company network.
  4. **Bug investigation with ranked suspect commits** plus test recommendations, in one workflow.
  5. **Knowledge base kept current by webhooks/Actions**, with measured freshness.
  6. **Open, inspectable evaluation:** retrieval and latency numbers published with raw data.
- **Limitations to state openly:** a student-scale deployment, fewer integrations (no Slack/Jira yet), smaller evaluation sets, and no enterprise SSO yet.

**Feature-matrix slide:** rows = evidence citations · commit/PR/issue history · symbol-level code search · bug investigation · test generation · self-hostable · local LLM · auto KB updates · mobile app · price. Columns = this project, Copilot, Cursor, Sourcegraph, Unblocked, Greptile, DeepWiki. Fill each cell only from the vendor's docs, with the date checked.

## 4. "What tools are companies using?" — our stack mapped to industry practice

| Layer | Our choice | Industry relevance |
|---|---|---|
| Containers | **Podman** + Podman Compose (rootless, daemonless, OCI) | Same OCI images run on Kubernetes/OpenShift; rootless containers are a security best practice |
| CI/CD | **GitHub Actions** + GHCR + a deploy job with manual approval | The standard CI for GitHub-hosted code |
| API | FastAPI + Pydantic (OpenAPI docs auto-generated) | Common Python API stack |
| RAG / LLM orchestration | **LangChain** + **LangGraph** | The most widely used open LLM application framework |
| Retrieval | ChromaDB (vectors) + BM25S (keywords) + RRF | Hybrid search is the standard production RAG pattern |
| Cache | Redis | Industry-default cache |
| Models | Hosted LLM API + local Ollama option | The cost/latency/privacy trade-off companies actually make |
| Security in CI | gitleaks, pip-audit, Trivy; HMAC-signed webhooks | Standard supply-chain checks |
| AI in the SDLC | Qodo (tests, PR review), an AI agent for issue→draft-PR | How teams add AI into pipelines with humans in the loop |
| Mobile | Kotlin + Jetpack Compose | Google's recommended Android toolkit |

## 5. How to *prove* value (evaluation, not claims)
1. **Retrieval quality:** expected-source hit rate, Recall@K and MRR on ~60 verified questions; compare no-RAG vs v1 vs v2.
2. **Answer trust:** citation correctness and faithfulness (verifier plus a human spot-check).
3. **Latency:** P50/P95/P99 per stage, compared with the v1 numbers (37.11 s average RAG answer).
4. **Small task study** (5–8 classmates, as the ethics rules allow): the same 6 tasks on an unfamiliar repo, half with the tool and half with GitHub search only. Measure time and correctness. Report it as a pilot study with its limitations.
5. **Bug check:** a few deliberately introduced bugs in a test repo with known commits; report whether the tool ranks the right commit in its top 3.
6. **Automation:** push → searchable time; duplicate-webhook rejection rate.
