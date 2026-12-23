"""Supabase Auth for FastAPI: every protected route calls require_user().

The bearer token is checked by asking Supabase Auth (GET /auth/v1/user), which
works with any signing-key type and honours sign-out and revocation. Only the
publishable (anon) key is used here. The role comes from the user's own
`profiles` row, read with the user's token under row-level security.

Fails closed: if Supabase is not configured, protected routes answer 503.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import requests
from fastapi import Depends, Header, HTTPException

_CACHE_TTL_SECONDS = 60
_CACHE_MAX = 512
_TIMEOUT = (5, 10)
_MAX_TOKEN_CHARS = 4096

_cache: Dict[str, Tuple[float, "CurrentUser"]] = {}
_cache_lock = threading.Lock()


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: Optional[str]
    role: str  # "user" | "admin"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def supabase_url() -> str:
    return os.environ.get("SUPABASE_URL", "").strip().rstrip("/")


def supabase_anon_key() -> str:
    return os.environ.get("SUPABASE_ANON_KEY", "").strip()


def _unauthorized(detail: str = "Sign in to continue.") -> HTTPException:
    return HTTPException(
        status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


def _bearer_token(authorization: Optional[str]) -> str:
    if not authorization:
        raise _unauthorized()
    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    if (
        scheme.lower() != "bearer"
        or not token
        or len(token) > _MAX_TOKEN_CHARS
        or token.count(".") != 2
    ):
        raise _unauthorized("Invalid authorization header.")
    return token


def _lookup_role(base: str, anon: str, token: str, user_id: str) -> Tuple[str, bool]:
    """(role, trusted). Reads the caller's row in `profiles`, filtered by the
    already-verified user id. Uses the server-side service key when set, so a
    missing grant or RLS policy cannot silently demote an admin; otherwise it
    falls back to the caller's own token under RLS. `trusted` is False when the
    lookup failed or found no row: the role is then "user" and is not cached."""
    service = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    try:
        response = requests.get(
            f"{base}/rest/v1/profiles",
            params={"id": f"eq.{user_id}", "select": "role"},
            headers={"apikey": service or anon,
                     "Authorization": f"Bearer {service or token}"},
            timeout=_TIMEOUT,
        )
        if not response.ok:
            print("Role lookup failed: HTTP", response.status_code)
            return "user", False
        rows = response.json()
        if not rows:
            print("Role lookup: no profiles row for this user")
            return "user", False
        return ("admin" if rows[0].get("role") == "admin" else "user"), True
    except Exception as e:
        print("Role lookup failed:", type(e).__name__)
        return "user", False  # least privilege when unknown


def _verify_token(token: str) -> CurrentUser:
    base, anon = supabase_url(), supabase_anon_key()
    if not base or not anon:
        raise HTTPException(status_code=503, detail="Authentication is not configured.")

    key = hashlib.sha256(token.encode()).hexdigest()
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return hit[1]

    try:
        response = requests.get(
            f"{base}/auth/v1/user",
            headers={"apikey": anon, "Authorization": f"Bearer {token}"},
            timeout=_TIMEOUT,
        )
    except requests.RequestException as e:
        print("Auth service unreachable:", type(e).__name__)
        raise HTTPException(status_code=503, detail="Authentication service unavailable.")
    if response.status_code in (400, 401, 403):
        raise _unauthorized("Your session has expired. Sign in again.")
    if not response.ok:
        raise HTTPException(status_code=503, detail="Authentication service unavailable.")

    try:
        body = response.json()
        user_id = str(uuid.UUID(str(body["id"])))
    except Exception:
        raise HTTPException(status_code=503, detail="Authentication service unavailable.")

    role, trusted = _lookup_role(base, anon, token, user_id)
    user = CurrentUser(id=user_id, email=body.get("email"), role=role)
    if trusted:  # a failed lookup is retried on the next request
        with _cache_lock:
            if len(_cache) >= _CACHE_MAX:
                _cache.clear()
            _cache[key] = (now + _CACHE_TTL_SECONDS, user)
    return user


def require_user(authorization: Optional[str] = Header(None)) -> CurrentUser:
    """Sync on purpose: FastAPI runs it in a worker thread, so the
    Supabase round trip never blocks the event loop."""
    return _verify_token(_bearer_token(authorization))


def require_admin(user: CurrentUser = Depends(require_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def clear_auth_cache() -> None:
    with _cache_lock:
        _cache.clear()
