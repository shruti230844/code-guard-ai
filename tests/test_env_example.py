"""`.env.example` is committed, so it must never hold a real secret."""

from __future__ import annotations

import re

from backend.config import PROJECT_ROOT

SECRET_NAME = re.compile(r"(_KEY|_TOKEN|SECRET|PASSWORD)$")


def _secret_values(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        name, value = line.split("=", 1)
        if SECRET_NAME.search(name.strip()):
            values[name.strip()] = value.strip()
    return values


def test_env_example_has_no_secret_values():
    values = _secret_values((PROJECT_ROOT / ".env.example").read_text(encoding="utf-8"))
    assert "OPENAI_API_KEY" in values and "JWT_SECRET" in values  # the check really sees the file
    filled = sorted(name for name, value in values.items() if value)
    assert filled == [], f"secret values found in .env.example (move them to .env): {filled}"


def test_secret_detection_rules():
    found = _secret_values("OPENAI_API_KEY=abc\nLLM_MAX_TOKENS=400\n# GITHUB_TOKEN=x\nADMIN_PASSWORD=\n")
    assert found == {"OPENAI_API_KEY": "abc", "ADMIN_PASSWORD": ""}  # names, not values, decide
