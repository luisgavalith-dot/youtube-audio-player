"""Simple JWT-based auth for the YouTube Audio Player.

Users are configured via the YAP_USERS env var as JSON:
    YAP_USERS='{"alice": "secret1", "bob": "secret2"}'
If unset, a single default user (admin / changeme) is created.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

SECRET_KEY = os.environ.get("YAP_SECRET_KEY", "dev-secret-change-me")
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = int(os.environ.get("YAP_TOKEN_MINUTES", "720"))  # 12 h

_bearer = HTTPBearer(auto_error=False)


def _load_users() -> dict:
    raw = os.environ.get("YAP_USERS")
    if raw:
        import json

        return json.loads(raw)
    return {"admin": "changeme"}


def verify_credentials(username: str, password: str) -> bool:
    return _load_users().get(username) == password


def create_token(username: str) -> str:
    payload = {
        "sub": username,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
    token: Optional[str] = None,
) -> str:
    # <audio>/<img> elements can't send an Authorization header, so the
    # stream endpoint also accepts the token as a ?token= query param.
    raw = credentials.credentials if credentials is not None else token
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(raw, SECRET_KEY, algorithms=[ALGORITHM])
        return payload["sub"]
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token") from None
