# Sweep.dev evaluation and the Sweep-equivalent workflow

## What the rubric asks for
"GitHub Actions CI/CD with Sweep.dev for automation." Sweep was known for a GitHub App: you labelled or created an issue, and the bot wrote the code change and opened a pull request.

## What we found (checked Nov 2026)
- Sweep's open-source repository README says the team is "now building an AI coding assistant for JetBrains", which points to a JetBrains Marketplace plugin. The issue → PR GitHub bot is no longer the product. (https://github.com/sweepai/sweep)
- An independent research page, last updated June 2026, describes Sweep as an AI coding assistant for JetBrains IDEs. Its features are autocomplete, an agent, inline edits, commit messages and code review; full features are JetBrains-only. (https://rywalker.com/research/sweep)
- **Conclusion:** the original Sweep GitHub automation cannot be installed today. Using the JetBrains plugin would not give a GitHub Actions pipeline.

## What we built instead (clearly an equivalent, not Sweep)
`.github/workflows/issue-to-pr.yml` reproduces Sweep's flow with a currently supported AI coding agent (the Claude Code GitHub Action):
1. A maintainer adds the label **`ai-fix`** to an issue. The workflow checks `author_association`, so only owners, members and collaborators can trigger it.
2. The agent reads `AGENTS.md`, makes a minimal change, adds tests, and runs `pytest` and `ruff`.
3. It pushes branch `ai-fix/issue-<n>` and opens a **draft PR** with "Closes #n".
4. `ci.yml` and `security.yml` run on the PR. A human reviews it, and only a human merges.

Related automation in the same pipeline:
- `kb-update.yml`: the knowledge base updates after every merge, push, PR or issue change.
- `test-gen.yml` (Qodo Cover) and `ai-review.yml` (Qodo PR-Agent).

## Status (2026-11-29): workflow ready, live demo **not run**
- `issue-to-pr.yml` is in the repository (`shruti230844/code-guard-ai`):
  - its actions are pinned to commit SHAs (`anthropics/claude-code-action` v1.0.290, `actions/checkout` v4.4.0);
  - it only opens **draft** PRs, and the prompt forbids pushing to main or merging.
- **The live demo was not run.** The Claude Code GitHub Action needs an `ANTHROPIC_API_KEY`, and the author decided not to buy one for the deadline (decision of 2026-11-29). So there is no run log or draft PR from this workflow yet. The checklist below is still open.
- **The rest of the automation pipeline is running on GitHub:**
  - `ci.yml` and `security.yml` are green;
  - `build.yml` publishes the image to GHCR;
  - Qodo Cover and PR-Agent run on Gemini (see `TESTING.md`).

## Evidence to collect for the report
- [ ] A screenshot of the issue with the `ai-fix` label.
- [ ] The workflow run log.
- [ ] The draft PR, with its CI checks and your review comments.
- [ ] One example where you rejected or changed the AI's proposal, which shows human-in-the-loop.

## Comparison
| | Sweep (original bot) | Our Sweep-equivalent |
|---|---|---|
| Available in 2026 | No (pivoted to JetBrains) | Yes |
| Trigger | issue / label | maintainer-applied `ai-fix` label |
| Output | PR | **draft** PR + CI + required human review |
| Runs in | Sweep's cloud | your GitHub Actions runner |
| Cost | was a subscription | your AI provider's API usage |
