"""/api/auth — register, login, refresh, me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.auth import (
    client_ip,
    current_user,
    decode_token,
    hash_password,
    issue_token_pair,
    login_limiter,
    verify_password,
)
from backend.config import Settings, get_settings
from database.db import get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(min_length=8, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: Credentials, settings: Settings = Depends(get_settings)):
    db = get_db()
    if not settings.allow_registration and db.count_users() > 0:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is disabled")
    if db.get_user(body.username):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists")
    role = "admin" if db.count_users() == 0 else "developer"
    db.create_user(body.username, hash_password(body.password), role)
    return {"username": body.username, "role": role}


@router.post("/login")
def login(body: Credentials, request: Request, settings: Settings = Depends(get_settings)):
    login_limiter.check(client_ip(request), settings.login_rate_limit_per_minute)
    user = get_db().get_user(body.username)
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    return {**issue_token_pair(user["username"], settings), "role": user["role"]}


@router.post("/refresh")
def refresh(body: RefreshRequest, settings: Settings = Depends(get_settings)):
    payload = decode_token(body.refresh_token, "refresh", settings)
    user = get_db().get_user(str(payload["sub"]))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User no longer exists")
    return issue_token_pair(user["username"], settings)


@router.get("/me")
def me(username: str | None = Depends(current_user)):
    if username is None:
        return {"username": None, "auth_required": False}
    user = get_db().get_user(username) or {}
    return {"username": username, "role": user.get("role"), "auth_required": True}
