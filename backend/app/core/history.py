"""Verification history in Supabase (PostgREST), written and read only here.

Uses the service-role (secret) key, server-side only, so users cannot insert
or edit history rows themselves and the audit trail stays trustworthy. Every
read is scoped in code (own rows, or admin) and RLS backs that up for any
direct client access. Without the key, persistence is skipped and the history
endpoints answer 503.
"""

from __future__ import annotations

import copy
import os
import re
import uuid
from typing import Any, Dict, List, Optional

import requests
from fastapi import HTTPException

from app.core.auth import CurrentUser, supabase_url

_TIMEOUT = (5, 15)
VERDICTS = ("GENUINE", "SUSPICIOUS", "FAKE", "UNVERIFIED")
DOC_TYPES = ("sslc", "hsc", "nptel")
ROLES = ("user", "admin")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LIST_COLUMNS = (
    "id,user_id,doc_type,filename,verdict,confidence,qr_domain,created_at,profiles(email)"
)


def _service_key() -> str:
    return os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()


def is_configured() -> bool:
    return bool(supabase_url() and _service_key())


def _headers(extra: Optional[dict] = None) -> dict:
    key = _service_key()
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    headers.update(extra or {})
    return headers


def _require_configured() -> None:
    if not is_configured():
        raise HTTPException(status_code=503, detail="History storage is not configured.")


def _request(method: str, path: str, **kwargs) -> requests.Response:
    _require_configured()
    try:
        response = requests.request(
            method, f"{supabase_url()}/rest/v1/{path}",
            headers=_headers(kwargs.pop("headers", None)), timeout=_TIMEOUT, **kwargs,
        )
    except requests.RequestException as e:
        print("History storage unreachable:", type(e).__name__)
        raise HTTPException(status_code=503, detail="History storage unavailable.")
    if not response.ok:
        print("History storage error: HTTP", response.status_code)
        raise HTTPException(status_code=502, detail="History storage request failed.")
    return response


# -- writing -----------------------------------------------------------------

def _storable_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """The verification result minus the raw OCR dump of the whole certificate."""
    stored = copy.deepcopy(result)
    metadata = stored.get("extracted_metadata")
    if isinstance(metadata, dict):
        metadata.pop("raw_text", None)
    return stored


def record_verification(user: CurrentUser, doc_type: str, filename: Optional[str],
                        result: Any) -> None:
    """Saves a finished verification. Never raises: it runs after the response
    has been sent, and a storage problem must not affect verification."""
    try:
        if not is_configured() or not isinstance(result, dict):
            return
        verdict = result.get("final_decision")
        if verdict not in VERDICTS:
            return  # errors are not history
        qr = result.get("qr_verification")
        row = {
            "user_id": user.id,
            "doc_type": doc_type.lower(),
            "filename": os.path.basename(str(filename or ""))[:255] or None,
            "verdict": verdict,
            "confidence": int(result.get("confidence_score") or 0),
            "qr_domain": (qr.get("domain") if isinstance(qr, dict) else None),
            "result_json": _storable_result(result),
        }
        _request("POST", "verification_history", json=row,
                 headers={"Prefer": "return=minimal"})
    except Exception as e:
        print("Could not save verification history:", type(e).__name__)


# -- reading -----------------------------------------------------------------

def _check_uuid(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{what} must be a UUID.")


def list_history(*, user_id: Optional[str] = None, verdict: Optional[str] = None,
                 doc_type: Optional[str] = None, since: Optional[str] = None,
                 until: Optional[str] = None, limit: int = 50,
                 offset: int = 0) -> List[dict]:
    """Newest first. Every filter is validated before it reaches PostgREST."""
    params: List[tuple] = [
        ("select", _LIST_COLUMNS), ("order", "created_at.desc"),
        ("limit", str(max(1, min(limit, 100)))), ("offset", str(max(0, offset))),
    ]
    if user_id:
        params.append(("user_id", "eq." + _check_uuid(user_id, "user_id")))
    if verdict:
        if verdict not in VERDICTS:
            raise HTTPException(status_code=422, detail="Unknown verdict.")
        params.append(("verdict", "eq." + verdict))
    if doc_type:
        if doc_type not in DOC_TYPES:
            raise HTTPException(status_code=422, detail="Unknown document type.")
        params.append(("doc_type", "eq." + doc_type))
    for name, value, op in (("since", since, "gte"), ("until", until, "lt")):
        if value:
            if not _DATE.match(value):
                raise HTTPException(status_code=422, detail=f"{name} must be YYYY-MM-DD.")
            params.append(("created_at", f"{op}.{value}"))
    return _request("GET", "verification_history", params=params).json()


def list_profiles(limit: int = 100) -> List[dict]:
    return _request("GET", "profiles", params=[
        ("select", "id,email,role,created_at"), ("order", "created_at.desc"),
        ("limit", str(max(1, min(limit, 500)))),
    ]).json()


def set_role(user_id: str, role: str) -> dict:
    if role not in ROLES:
        raise HTTPException(status_code=422, detail="Role must be 'user' or 'admin'.")
    rows = _request("PATCH", "profiles",
                    params=[("id", "eq." + _check_uuid(user_id, "user_id")),
                            ("select", "id,email,role")],
                    json={"role": role},
                    headers={"Prefer": "return=representation"}).json()
    if not rows:
        raise HTTPException(status_code=404, detail="User not found.")
    return rows[0]


# -- deleting ----------------------------------------------------------------

def _json_rows(response: requests.Response) -> Optional[List[dict]]:
    if getattr(response, "status_code", None) == 204:
        return None
    content = getattr(response, "content", None)
    if isinstance(content, (bytes, bytearray)) and len(content) == 0:
        return None
    try:
        data = response.json()
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def delete_history_record(record_id: str, actor: CurrentUser) -> Dict[str, Any]:
    """Deletes one verification_history row. Allowed only for the owner or an admin."""
    rid = _check_uuid(record_id, "record_id")
    rows = _request(
        "GET",
        "verification_history",
        params=[("id", "eq." + rid), ("select", "id,user_id")],
    ).json()
    if not rows:
        raise HTTPException(status_code=404, detail="History record not found.")

    owner_id = str(rows[0].get("user_id") or "")
    if not actor.is_admin and owner_id != actor.id:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to delete this history record.",
        )

    params: List[tuple] = [("id", "eq." + rid)]
    if not actor.is_admin:
        params.append(("user_id", "eq." + actor.id))

    resp = _request(
        "DELETE",
        "verification_history",
        params=params,
        headers={"Prefer": "return=representation"},
    )
    deleted = _json_rows(resp)
    if deleted is not None and len(deleted) == 0:
        raise HTTPException(status_code=404, detail="History record not found.")
    return {"deleted": len(deleted) if deleted is not None else 1, "id": rid}


def clear_history(
    actor: CurrentUser,
    *,
    user_id: Optional[str] = None,
    all_users: bool = False,
) -> Dict[str, Any]:
    """Clears verification_history for the caller, or (admin only) a target user or all users."""
    if all_users:
        if not actor.is_admin:
            raise HTTPException(status_code=403, detail="Admin access required.")
        params: List[tuple] = [("id", "not.is.null")]
        scope = "all"
    else:
        target_id = _check_uuid(user_id, "user_id") if user_id else actor.id
        if target_id != actor.id and not actor.is_admin:
            raise HTTPException(status_code=403, detail="Admin access required.")
        params = [("user_id", "eq." + target_id)]
        scope = "user"

    resp = _request(
        "DELETE",
        "verification_history",
        params=params,
        headers={"Prefer": "return=representation"},
    )
    deleted = _json_rows(resp)
    return {"deleted": len(deleted) if deleted is not None else 0, "scope": scope}


# -- aggregates --------------------------------------------------------------

_STAT_COLUMNS = "user_id,doc_type,verdict,confidence,created_at"
_STAT_PAGE = 1000
_STAT_MAX_PAGES = 5  # newest 5000 rows; `truncated` tells the UI


def summarize(user_id: Optional[str] = None, per_user: bool = False) -> Dict[str, Any]:
    """Counts for the dashboards, computed from light columns only."""
    rows: List[dict] = []
    truncated = False
    for page in range(_STAT_MAX_PAGES):
        params: List[tuple] = [
            ("select", _STAT_COLUMNS), ("order", "created_at.desc"),
            ("limit", str(_STAT_PAGE)), ("offset", str(page * _STAT_PAGE)),
        ]
        if user_id:
            params.append(("user_id", "eq." + _check_uuid(user_id, "user_id")))
        chunk = _request("GET", "verification_history", params=params).json()
        rows.extend(chunk)
        if len(chunk) < _STAT_PAGE:
            break
    else:
        truncated = True

    by_verdict = {v: 0 for v in VERDICTS}
    by_doc = {d: 0 for d in DOC_TYPES}
    by_day: Dict[str, int] = {}
    users: Dict[str, Dict[str, Any]] = {}
    total_conf = 0
    for r in rows:
        by_verdict[r.get("verdict")] = by_verdict.get(r.get("verdict"), 0) + 1
        by_doc[r.get("doc_type")] = by_doc.get(r.get("doc_type"), 0) + 1
        total_conf += int(r.get("confidence") or 0)
        created = str(r.get("created_at") or "")
        day = created[:10]
        if day:
            by_day[day] = by_day.get(day, 0) + 1
        if per_user:
            u = users.setdefault(r.get("user_id"), {"count": 0, "last_active": created})
            u["count"] += 1
            if created > u["last_active"]:
                u["last_active"] = created
    out: Dict[str, Any] = {
        "total": len(rows),
        "truncated": truncated,
        "by_verdict": by_verdict,
        "by_doc_type": by_doc,
        "average_confidence": round(total_conf / len(rows)) if rows else 0,
        "by_day": [{"date": d, "count": c} for d, c in sorted(by_day.items())],
    }
    if per_user:
        out["per_user"] = users
    return out
