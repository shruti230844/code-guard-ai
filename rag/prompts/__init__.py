"""Versioned prompt templates. The version name is recorded on every answer."""

from __future__ import annotations

from pathlib import Path

from langchain_core.prompts import ChatPromptTemplate

PROMPT_DIR = Path(__file__).parent

# intent -> active template file (bump the version to A/B test prompts)
ACTIVE = {
    "code": "answer_v1",
    "docs": "answer_v1",
    "history": "history_v1",
    "bug": "bug_v1",
    "pr_issue": "history_v1",
}

SYSTEM_FILE = "system_v1"


def load(name: str) -> str:
    return (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")


def prompt_for(intent: str) -> tuple[ChatPromptTemplate, str]:
    """Return (template, version_name) for an intent."""
    version = ACTIVE.get(intent, "answer_v1")
    template = ChatPromptTemplate.from_messages(
        [("system", load(SYSTEM_FILE)), ("human", load(version))]
    )
    return template, f"{SYSTEM_FILE}+{version}"
