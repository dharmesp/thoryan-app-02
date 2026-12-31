"""/api/settings/*: server settings edited from the dashboard's Settings pages.

Reading needs a signed-in user. Changing needs a settings admin (an email in SETTINGS_ADMINS);
while SETTINGS_ADMINS is empty any signed-in user may change them (the page warns about it).
Secret keys are write-only. A Supabase change must pass a live test first: a wrong URL or key
would stop everyone from signing in.
"""
import base64
import json
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from . import config_store
from .invite import _caller_user

router = APIRouter(prefix="/api/settings")

URL_RE = re.compile(r"^https://[a-z0-9-]+\.supabase\.co$", re.I)
TABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
EMAIL_RE = re.compile(r"^[^\s@,]+@[^\s@,]+\.[^\s@,]+$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9._\-]+$")


def require_admin(authorization: str | None):
    user = _caller_user(authorization)
    admins = config_store.admins()
    if admins and (user.email or "").lower() not in admins:
        raise HTTPException(403, "Only settings admins (SETTINGS_ADMINS) can change server settings.")
    return user


def _hint(v: str) -> str:
    return f"…{v[-4:]}" if len(v) >= 8 else ("set" if v else "")


def _is_secret_key(k: str) -> bool:
    if k.startswith("sb_secret_"):
        return True
    parts = k.split(".")
    if len(parts) == 3:  # legacy JWT key: look at the role claim
        try:
            pad = parts[1] + "=" * (-len(parts[1]) % 4)
            return json.loads(base64.urlsafe_b64decode(pad)).get("role") == "service_role"
        except ValueError:
            return False
    return False


def _origins(raw: str) -> list[str]:
    out = []
    for o in (x.strip().rstrip("/") for x in raw.split(",")):
        if not o:
            continue
        p = urlsplit(o)
        if p.scheme not in ("http", "https") or not p.netloc or p.path or p.query:
            raise HTTPException(400, f"Allowed origin '{o}' must look like https://host or http://host:port (no path).")
        out.append(f"{p.scheme}://{p.netloc}".lower())
    if not out:
        raise HTTPException(400, "At least one allowed origin is required (the first is used for invitation links).")
    return out


def _view(user) -> dict:
    admins = sorted(config_store.admins())
    sec = os.getenv("SUPABASE_SECRET_KEY", "").strip()
    return {
        "supabase_url": os.getenv("SUPABASE_URL", "").strip(),
        "publishable_key": os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip(),
        "secret_key_set": bool(sec), "secret_key_hint": _hint(sec),
        "telemetry_table": os.getenv("TELEMETRY_TABLE", "ampminer_readings").strip(),
        "allowed_origins": os.getenv("ALLOWED_ORIGINS", "").strip(),
        "admins": admins, "admins_configured": bool(admins),
        "you": user.email, "you_are_admin": not admins or (user.email or "").lower() in admins,
        "storage": config_store.storage_label(), "saved_from_page": sorted(config_store.overridden()),
    }


@router.get("/server")
def get_server(authorization: str | None = Header(default=None)):
    return _view(_caller_user(authorization))


class SupabaseTestIn(BaseModel):
    supabase_url: str = Field(max_length=200)
    publishable_key: str = Field(max_length=2048)
    secret_key: str | None = Field(default=None, max_length=4096)  # blank: test the saved one
    telemetry_table: str = Field(max_length=63)


def _test_supabase(url: str, pkey: str, skey: str, table: str) -> list[dict]:
    """Live checks; each item {check, ok, detail}."""
    url = url.strip().rstrip("/")
    out = []
    with httpx.Client(timeout=10) as c:
        try:
            r = c.get(f"{url}/auth/v1/settings", headers={"apikey": pkey})
            out.append({"check": "Project URL + publishable key (sign-in service)", "ok": r.status_code == 200,
                        "detail": "OK" if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:160]}"})
        except httpx.HTTPError as e:
            out.append({"check": "Project URL reachable", "ok": False, "detail": str(e)[:200]})
            return out
        r = c.get(f"{url}/rest/v1/{table}", params={"select": "*", "limit": "1"},
                  headers={"apikey": pkey, "Authorization": f"Bearer {pkey}"})
        if r.status_code == 200:
            n = len(r.json())
            detail = "readable without sign-in (RLS not applied yet)" if n else "exists (rows are hidden until a user signs in)"
            out.append({"check": f"Table {table}", "ok": True, "detail": detail})
        else:
            out.append({"check": f"Table {table}", "ok": False, "detail": f"HTTP {r.status_code}: {r.text[:160]}"})
        if skey:
            r = c.get(f"{url}/auth/v1/admin/users", params={"per_page": "1"},
                      headers={"apikey": skey, "Authorization": f"Bearer {skey}"})
            out.append({"check": "Secret key (invitations)", "ok": r.status_code == 200,
                        "detail": "OK" if r.status_code == 200 else f"HTTP {r.status_code}"})
    return out


def _validate_supabase(url: str, pkey: str, skey: str, table: str):
    if not URL_RE.match(url):
        raise HTTPException(400, "Supabase URL must look like https://<project-ref>.supabase.co")
    if not pkey or not TOKEN_RE.match(pkey):
        raise HTTPException(400, "Publishable key is required.")
    if _is_secret_key(pkey):
        raise HTTPException(400, "That is a secret key. The publishable key goes to browsers; put the secret key in its own field.")
    if skey and (not TOKEN_RE.match(skey) or not _is_secret_key(skey)):
        raise HTTPException(400, "Secret key must be a secret / service_role key (sb_secret_… or a service_role JWT).")
    if not TABLE_RE.match(table):
        raise HTTPException(400, "Table name may contain only letters, digits and underscores.")


@router.post("/server/test")
def test_server(body: SupabaseTestIn, authorization: str | None = Header(default=None)):
    require_admin(authorization)
    url = body.supabase_url.strip().rstrip("/")
    skey = (body.secret_key or "").strip() or os.getenv("SUPABASE_SECRET_KEY", "").strip()
    _validate_supabase(url, body.publishable_key.strip(), skey, body.telemetry_table.strip())
    return {"results": _test_supabase(url, body.publishable_key.strip(), skey, body.telemetry_table.strip())}


class ServerIn(BaseModel):
    supabase_url: str = Field(max_length=200)
    publishable_key: str = Field(max_length=2048)
    secret_key: str | None = Field(default=None, max_length=4096)  # blank / None keeps the saved key
    telemetry_table: str = Field(max_length=63)
    allowed_origins: str = Field(max_length=2000)
    admins: str = Field(default="", max_length=2000)  # comma-separated emails


@router.put("/server")
def put_server(body: ServerIn, authorization: str | None = Header(default=None)):
    user = require_admin(authorization)
    url = body.supabase_url.strip().rstrip("/")
    pkey, table = body.publishable_key.strip(), body.telemetry_table.strip()
    skey = (body.secret_key or "").strip()
    _validate_supabase(url, pkey, skey, table)
    origins = _origins(body.allowed_origins)
    admins = [e.strip().lower() for e in body.admins.split(",") if e.strip()]
    bad = [e for e in admins if not EMAIL_RE.match(e)]
    if bad:
        raise HTTPException(400, f"Not an email address: {', '.join(bad)}")
    if admins and (user.email or "").lower() not in admins:
        raise HTTPException(400, f"Keep your own email ({user.email}) in the admin list, or you would lock yourself out.")

    getenv = os.getenv
    supabase_changed = (url != getenv("SUPABASE_URL", "").strip().rstrip("/")
                        or pkey != getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
                        or table != getenv("TELEMETRY_TABLE", "").strip() or bool(skey))
    if supabase_changed:
        results = _test_supabase(url, pkey, skey or getenv("SUPABASE_SECRET_KEY", "").strip(), table)
        failed = [r for r in results if not r["ok"]]
        if failed:
            raise HTTPException(400, "Not saved: the new Supabase settings failed the test: " +
                                "; ".join(f"{r['check']}: {r['detail']}" for r in failed))
    values = {"SUPABASE_URL": url, "SUPABASE_PUBLISHABLE_KEY": pkey, "TELEMETRY_TABLE": table,
              "ALLOWED_ORIGINS": ",".join(origins), "SETTINGS_ADMINS": ",".join(admins)}
    if skey:
        values["SUPABASE_SECRET_KEY"] = skey
    try:
        config_store.save(values)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"Could not save the settings: {e}")
    return _view(user)
