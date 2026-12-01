"""Authentication: scrypt password hashing, JWT access/refresh tokens, login rate limit."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.config import Settings, get_settings
from database.db import get_db

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
_bearer = HTTPBearer(auto_error=False)


# ----------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P
    )
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    salt = base64.b64decode(salt_b64)
    expected = base64.b64decode(digest_b64)
    actual = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P
    )
    return hmac.compare_digest(actual, expected)


# -------------------------------------------------------------------- tokens
def create_token(username: str, kind: str, settings: Settings) -> str:
    now = datetime.now(UTC)
    lifetime = (
        timedelta(minutes=settings.jwt_access_minutes)
        if kind == "access"
        else timedelta(days=settings.jwt_refresh_days)
    )
    payload = {
        "sub": username,
        "type": kind,
        "iat": int(now.timestamp()),
        "exp": int((now + lifetime).timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str, expected_kind: str, settings: Settings) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from error
    if payload.get("type") != expected_kind:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")
    return payload


def issue_token_pair(username: str, settings: Settings) -> dict[str, Any]:
    return {
        "access_token": create_token(username, "access", settings),
        "refresh_token": create_token(username, "refresh", settings),
        "token_type": "bearer",
        "expires_in": settings.jwt_access_minutes * 60,
    }


# ------------------------------------------------------------- dependencies
def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> str | None:
    """Return the username, or None when auth is disabled (local development)."""
    if credentials is None:
        if settings.auth_required:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login required")
        return None
    payload = decode_token(credentials.credentials, "access", settings)
    return str(payload["sub"])


# ----------------------------------------------------------- rate limiting
class LoginRateLimiter:
    """Sliding-window limit per client IP (in-process; enough for one server)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_minute: int) -> None:
        now = time.monotonic()
        window = self._hits[key]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= limit_per_minute:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts; try again in a minute"
            )
        window.append(now)


login_limiter = LoginRateLimiter()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def ensure_admin_user(settings: Settings) -> None:
    """Create the first admin from ADMIN_USERNAME/ADMIN_PASSWORD if no users exist."""
    db = get_db()
    if settings.admin_username and settings.admin_password and db.count_users() == 0:
        db.create_user(settings.admin_username, hash_password(settings.admin_password), "admin")
