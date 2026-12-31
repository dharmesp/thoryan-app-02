"""POST /api/invite-user — Python port of supabase/functions/invite-user.

Caller must send their Supabase access token and be a platform admin, or an
org_admin of the target organization. Existing accounts are added to the
organization instead of being re-invited.
"""
import logging
import re
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from postgrest import APIError
from pydantic import BaseModel

from .clients import admin_client, public_client
from .settings import get_settings

log = logging.getLogger("ampminer.invite")
router = APIRouter()

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MAX_USER_PAGES = 50


class InviteRequest(BaseModel):
    email: str
    org_id: UUID
    role: Literal["org_admin", "technician", "viewer"] = "viewer"
    redirect_to: str | None = None


def _origin(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def _caller_user(authorization: str | None):
    """The signed-in Supabase user behind a Bearer access token, or 401."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Unauthorized")
    try:
        res = public_client().auth.get_user(authorization.removeprefix("Bearer ").strip())
    except Exception:
        raise HTTPException(401, "Unauthorized")
    if not res or not res.user:
        raise HTTPException(401, "Unauthorized")
    return res.user


def _caller_id(authorization: str | None) -> str:
    return _caller_user(authorization).id


def _find_user_id(email: str) -> str | None:
    admin = admin_client().auth.admin
    for page in range(1, MAX_USER_PAGES + 1):
        users = admin.list_users(page=page, per_page=1000)
        for u in users:
            if (u.email or "").lower() == email:
                return u.id
        if len(users) < 1000:
            return None
    return None


@router.post("/api/invite-user", status_code=201)
def invite_user(body: InviteRequest, authorization: str | None = Header(default=None)):
    settings = get_settings()
    if not settings.invite_enabled:
        raise HTTPException(503, "Invitations are not configured on this server.")

    caller = _caller_id(authorization)
    email = body.email.strip().lower()
    org_id = str(body.org_id)
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Valid email, org_id and allowed role are required")

    db = admin_client()
    is_platform_admin = bool(
        db.table("platform_admins").select("user_id").eq("user_id", caller).limit(1).execute().data
    )
    # Membership is looked up for the *target* org, so an org_admin can only invite into their own org.
    membership = (
        db.table("org_members").select("role").eq("org_id", org_id).eq("user_id", caller)
        .limit(1).execute().data
    )
    if not is_platform_admin and not (membership and membership[0]["role"] == "org_admin"):
        raise HTTPException(403, "Forbidden")

    if not db.table("organizations").select("id").eq("id", org_id).limit(1).execute().data:
        raise HTTPException(404, "Organization not found")

    redirect_to = body.redirect_to or f"{settings.allowed_origins[0]}/index.html"
    if _origin(redirect_to) not in settings.allowed_origins:
        raise HTTPException(400, "Invalid redirect URL")

    existing_user = False
    try:
        invited = admin_client().auth.admin.invite_user_by_email(email, {"redirect_to": redirect_to})
        user_id = invited.user.id
    except Exception:
        user_id = _find_user_id(email)
        if not user_id:
            log.exception("Invitation failed")
            raise HTTPException(400, "Invitation could not be sent.")
        existing_user = True

    try:
        db.table("org_members").insert({"org_id": org_id, "user_id": user_id, "role": body.role}).execute()
    except APIError as e:
        if e.code == "23505":
            raise HTTPException(409, "This user is already a member of the organization.")
        log.error("Membership insert failed: %s", e.code)
        raise HTTPException(500, "Invitation was sent but membership setup failed; contact platform support.")

    try:
        db.table("audit_logs").insert({
            "actor_user_id": caller,
            "action": "user_added_to_org" if existing_user else "user_invited",
            "org_id": org_id,
            "target_user_id": user_id,
            "details": {"email": email, "role": body.role},
        }).execute()
    except APIError as e:
        log.error("Audit log insert failed: %s", e.code)

    return {"ok": True, "invited_user_id": user_id, "existing_user": existing_user}
