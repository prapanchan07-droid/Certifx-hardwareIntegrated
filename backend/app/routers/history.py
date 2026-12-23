import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.core import history
from app.core.auth import CurrentUser, require_admin, require_user

router = APIRouter(prefix="/api", tags=["History & Admin"])


@router.get("/me")
def me(user: CurrentUser = Depends(require_user)):
    return {"id": user.id, "email": user.email, "role": user.role}


@router.get("/history")
def my_history(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_user),
):
    """The signed-in user's own verifications, newest first."""
    return history.list_history(user_id=user.id, limit=limit, offset=offset)


@router.get("/history/summary")
def my_summary(user: CurrentUser = Depends(require_user)):
    return history.summarize(user_id=user.id)


@router.delete("/history/{record_id}")
def delete_my_history_record(
    record_id: str,
    user: CurrentUser = Depends(require_user),
):
    return history.delete_history_record(record_id, user)


@router.delete("/history")
def clear_my_history(
    user_id: Optional[str] = None,
    all_users: bool = Query(False),
    user: CurrentUser = Depends(require_user),
):
    return history.clear_history(user, user_id=user_id, all_users=all_users)


@router.get("/admin/summary")
def system_summary(admin: CurrentUser = Depends(require_admin)):
    return history.summarize(per_user=True)


@router.get("/admin/history")
def all_history(
    user_id: Optional[str] = None,
    verdict: Optional[str] = None,
    doc_type: Optional[str] = None,
    since: Optional[str] = None,
    until: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin: CurrentUser = Depends(require_admin),
):
    return history.list_history(
        user_id=user_id, verdict=verdict, doc_type=doc_type,
        since=since, until=until, limit=limit, offset=offset,
    )


@router.get("/admin/users")
def users(admin: CurrentUser = Depends(require_admin)):
    return history.list_profiles()


class RoleChange(BaseModel):
    role: Literal["user", "admin"]


@router.patch("/admin/users/{user_id}/role")
def change_role(user_id: str, change: RoleChange,
                admin: CurrentUser = Depends(require_admin)):
    try:
        user_id = str(uuid.UUID(user_id))
    except ValueError:
        raise HTTPException(status_code=422, detail="user_id must be a UUID.")
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot change your own role.")
    return history.set_role(user_id, change.role)
