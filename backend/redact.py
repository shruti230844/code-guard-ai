"""Remove credentials from text that may be shown to users or written to logs."""

from __future__ import annotations

import base64
import re

_PATTERNS = [
    re.compile(r"\b(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{10,}"),  # GitHub tokens
    re.compile(r"(?i)(authorization:\s*(?:basic|bearer|token)\s+)(?!\[redacted\])[^\s'\"\]]+"),  # auth headers
]


def redact(text: str) -> str:
    text = _PATTERNS[0].sub("[redacted]", text)
    return _PATTERNS[1].sub(r"\1[redacted]", text)


def git_auth_args(token: str) -> list[str]:
    """git -c option that authenticates HTTPS requests to GitHub with a token.

    GitHub's git endpoint expects HTTP Basic auth; a "bearer" header is rejected for personal access tokens.
    """
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.extraheader=AUTHORIZATION: basic {basic}"]
