"""ChirpStack bin-profile uploads: /api/chirpstack/*.

The ONLY downlink this backend can send is a bin-profile upload: the 4-digit Profile ID
(1000-9999) as 2 bytes, big-endian, on the profile FPort. There is no free-form message endpoint.

Settings live on the server only (CHIRPSTACK_* in the project .env). The API key is
write-only: the browser sees a hint like "…sc38", never the key itself. Every call
requires a signed-in Supabase user (Authorization: Bearer <access token>).

Stage 1 (now): any signed-in user may send. Once migrations 0001/0002 are applied this
should be limited to org_admin / technician roles and per-org ChirpStack servers.
"""
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone

import grpc
from chirpstack_api import api
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from .invite import _caller_id
from . import server_settings
from .server_settings import require_admin
from . import config_store
from .settings import ROOT_DIR

log = logging.getLogger("ampminer.chirpstack")
router = APIRouter(prefix="/api/chirpstack")

# Upload history: on the Fly volume when DATA_DIR is set (survives deploys), else logs/ locally.
HISTORY_FILE = (config_store.data_dir() or ROOT_DIR / "logs") / "downlinks.jsonl"
HISTORY_LIMIT = 200
TIMEOUT = 10  # seconds per gRPC call
DEV_EUI_RE = re.compile(r"^[0-9a-fA-F]{16}$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_lock = threading.Lock()


# ---------- settings (.env) ----------
def _int_env(name: str, default: int, lo: int, hi: int) -> int:
    try:
        return min(hi, max(lo, int(os.getenv(name, "") or default)))
    except ValueError:
        return default


def _cfg() -> dict:
    return {
        "address": os.getenv("CHIRPSTACK_ADDRESS", "").strip(),
        "api_key": os.getenv("CHIRPSTACK_API_KEY", "").strip(),
        "application_id": os.getenv("CHIRPSTACK_APPLICATION_ID", "").strip(),
        "tls": os.getenv("CHIRPSTACK_TLS", "false").strip().lower() in ("1", "true", "yes"),
        # FPort the firmware listens on for profile IDs.
        "profile_f_port": _int_env("CHIRPSTACK_PROFILE_FPORT", 11, 1, 223),
    }


def _public(c: dict) -> dict:
    k = c["api_key"]
    return {
        "address": c["address"], "application_id": c["application_id"], "tls": c["tls"],
        "profile_f_port": c["profile_f_port"],
        "api_key_set": bool(k), "api_key_hint": f"…{k[-4:]}" if len(k) >= 8 else ("set" if k else ""),
        "configured": bool(c["address"] and k and c["application_id"]),
        # On Fly.io the filesystem is rebuilt on every deploy: settings must be Fly secrets there.
        # On Fly without a volume (no DATA_DIR) a saved file would vanish on the next deploy.
        "editable": bool(config_store.data_dir()) or not os.getenv("FLY_APP_NAME"),
        "storage": config_store.storage_label(),
    }


def _norm_address(a: str) -> tuple[str, bool | None]:
    """'http(s)://host:port/' -> ('host:port', tls hint)."""
    a = a.strip()
    tls = None
    m = re.match(r"^(https?)://", a, re.I)
    if m:
        tls = m.group(1).lower() == "https"
        a = a[m.end():]
    a = a.split("/")[0]
    if a and ":" not in a:
        a += ":443" if tls else ":8080"
    return a, tls


class SettingsIn(BaseModel):
    address: str = Field(max_length=255)
    api_key: str | None = Field(default=None, max_length=2048)  # blank / None keeps the saved key
    application_id: str = Field(max_length=64)
    tls: bool = False
    profile_f_port: int = Field(11, ge=1, le=223)


def _validate(body: SettingsIn) -> dict:
    address, tls_hint = _norm_address(body.address)
    if not re.match(r"^[A-Za-z0-9.\-\[\]:]+:\d{1,5}$", address):
        raise HTTPException(400, "Address must look like host:port, e.g. chirpstack.example.com:8080")
    if not UUID_RE.match(body.application_id.strip()):
        raise HTTPException(400, "Application ID must be the UUID from ChirpStack → Applications → your app.")
    key = (body.api_key or "").strip()
    if key and not re.match(r"^[A-Za-z0-9._\-]+$", key):
        raise HTTPException(400, "API key contains unexpected characters.")
    c = _cfg()
    return {
        "address": address, "api_key": key or c["api_key"], "application_id": body.application_id.strip(),
        "tls": body.tls if tls_hint is None else tls_hint,
        "profile_f_port": body.profile_f_port,
    }


# ---------- gRPC ----------
def _channel(c: dict):
    if c["tls"]:
        return grpc.secure_channel(c["address"], grpc.ssl_channel_credentials())
    return grpc.insecure_channel(c["address"])


def _meta(c: dict):
    return [("authorization", f"Bearer {c['api_key']}")]


def _grpc_error(e: grpc.RpcError) -> HTTPException:
    code = e.code() if hasattr(e, "code") else None
    detail = e.details() if hasattr(e, "details") else str(e)
    msgs = {
        grpc.StatusCode.UNAVAILABLE: "ChirpStack is not reachable at that address (check host, port and TLS).",
        grpc.StatusCode.UNAUTHENTICATED: "ChirpStack rejected the API key.",
        grpc.StatusCode.PERMISSION_DENIED: "The API key is not allowed to do this.",
        grpc.StatusCode.NOT_FOUND: "Not found in ChirpStack.",
        grpc.StatusCode.DEADLINE_EXCEEDED: "ChirpStack did not answer in time.",
    }
    return HTTPException(502, f"{msgs.get(code, 'ChirpStack error.')} ({code.name if code else 'error'}: {detail})")


def _require(c: dict):
    if not (c["address"] and c["api_key"] and c["application_id"]):
        raise HTTPException(409, "ChirpStack is not configured. Open Settings › ChirpStack server.")


def _ts(t) -> str | None:
    return t.ToDatetime(tzinfo=timezone.utc).isoformat() if t and t.seconds else None


def _list_devices(c: dict) -> list[dict]:
    out, offset = [], 0
    with _channel(c) as ch:
        stub = api.DeviceServiceStub(ch)
        while True:
            r = stub.List(api.ListDevicesRequest(application_id=c["application_id"], limit=100, offset=offset),
                          metadata=_meta(c), timeout=TIMEOUT)
            out += [{"dev_eui": d.dev_eui, "name": d.name, "description": d.description,
                     "profile": d.device_profile_name, "last_seen": _ts(d.last_seen_at)} for d in r.result]
            offset += len(r.result)
            if not r.result or offset >= r.total_count or offset >= 2000:
                return out


def _resolve(c: dict, device: str) -> tuple[str, str]:
    """Dashboard device name (or a DevEUI) -> (dev_eui, name)."""
    device = device.strip()
    devices = _list_devices(c)
    for d in devices:
        if d["name"].lower() == device.lower() or d["dev_eui"].lower() == device.lower():
            return d["dev_eui"], d["name"]
    if DEV_EUI_RE.match(device):
        return device.lower(), device
    raise HTTPException(404, f"No device named '{device}' in this ChirpStack application.")


def _history_add(entry: dict):
    with _lock:
        HISTORY_FILE.parent.mkdir(exist_ok=True)
        with HISTORY_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


def _history(dev_eui: str) -> tuple[list[dict], set[str]]:
    """Newest-first downlinks for a device, and the ids removed by a queue flush."""
    if not HISTORY_FILE.exists():
        return [], set()
    with _lock:
        lines = HISTORY_FILE.read_text(encoding="utf-8").splitlines()
    rows, flushed = [], set()
    for line in reversed(lines):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("dev_eui") != dev_eui:
            continue
        if r.get("type") == "flush":
            flushed.update(r.get("ids", []))
        elif len(rows) < HISTORY_LIMIT:
            rows.append(r)
    return rows, flushed


# ---------- endpoints ----------
@router.get("/settings")
def get_settings_(authorization: str | None = Header(default=None)):
    user = server_settings._caller_user(authorization)
    admins = config_store.admins()
    return {**_public(_cfg()), "you_are_admin": not admins or (user.email or "").lower() in admins}


@router.put("/settings")
def put_settings(body: SettingsIn, authorization: str | None = Header(default=None)):
    caller = require_admin(authorization).id
    if os.getenv("FLY_APP_NAME") and not config_store.data_dir():
        raise HTTPException(409, "On Fly.io without a volume (DATA_DIR), set CHIRPSTACK_* as Fly secrets instead.")
    c = _validate(body)
    if not c["api_key"]:
        raise HTTPException(400, "API key is required (ChirpStack → API keys → Add API key).")
    values = {
        "CHIRPSTACK_ADDRESS": c["address"], "CHIRPSTACK_API_KEY": c["api_key"],
        "CHIRPSTACK_APPLICATION_ID": c["application_id"], "CHIRPSTACK_TLS": "true" if c["tls"] else "false",
        "CHIRPSTACK_PROFILE_FPORT": str(c["profile_f_port"]),
    }
    try:
        config_store.save(values)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"Could not save the settings: {e}")
    log.info("ChirpStack settings saved by %s", caller)
    return _public(_cfg())


class TestIn(BaseModel):
    settings: SettingsIn | None = None  # test unsaved values; omitted = saved settings


@router.post("/test")
def test(body: TestIn, authorization: str | None = Header(default=None)):
    _caller_id(authorization)
    c = _validate(body.settings) if body.settings else _cfg()
    if body.settings and not c["api_key"]:
        raise HTTPException(400, "Enter the API key (ChirpStack → API keys → Add API key).")
    _require(c)
    try:
        with _channel(c) as ch:
            app = api.ApplicationServiceStub(ch).Get(api.GetApplicationRequest(id=c["application_id"]),
                                                     metadata=_meta(c), timeout=TIMEOUT)
        devices = _list_devices(c)
    except grpc.RpcError as e:
        raise _grpc_error(e)
    return {"ok": True, "application": app.application.name, "devices": devices}


@router.get("/devices")
def devices(authorization: str | None = Header(default=None)):
    _caller_id(authorization)
    c = _cfg()
    _require(c)
    try:
        return {"devices": _list_devices(c)}
    except grpc.RpcError as e:
        raise _grpc_error(e)


class ProfileUploadIn(BaseModel):
    device: str = Field(min_length=1, max_length=128)  # dashboard device name or DevEUI
    # The 4-digit Profile ID is the whole payload: 2 bytes, big-endian (1060 -> 04 24).
    profile_code: int = Field(ge=1000, le=9999)
    # Key and name are kept in the history for display only; they are never sent.
    profile: str | None = Field(default=None, max_length=64)
    profile_name: str | None = Field(default=None, max_length=120)
    confirmed: bool = False


PROFILE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@router.post("/profile", status_code=201)
def upload_profile(body: ProfileUploadIn, authorization: str | None = Header(default=None)):
    caller = _caller_id(authorization)
    c = _cfg()
    _require(c)
    if body.profile and not PROFILE_KEY_RE.match(body.profile):
        raise HTTPException(400, "Profile key must be letters, digits, '-', '_' or '.'.")
    payload = body.profile_code.to_bytes(2, "big")
    f_port = c["profile_f_port"]
    try:
        dev_eui, dev_name = _resolve(c, body.device)
        with _channel(c) as ch:
            r = api.DeviceServiceStub(ch).Enqueue(
                api.EnqueueDeviceQueueItemRequest(queue_item=api.DeviceQueueItem(
                    dev_eui=dev_eui, f_port=f_port, confirmed=body.confirmed, data=payload)),
                metadata=_meta(c), timeout=TIMEOUT)
    except grpc.RpcError as e:
        raise _grpc_error(e)
    entry = {
        "id": r.id, "at": datetime.now(timezone.utc).isoformat(), "by": caller, "device": dev_name,
        "dev_eui": dev_eui, "f_port": f_port, "confirmed": body.confirmed, "kind": "profile",
        "bytes": len(payload), "hex": payload.hex(), "profile_code": body.profile_code, "profile": body.profile,
        "profile_name": "".join(ch for ch in (body.profile_name or "") if ch.isprintable()).strip() or None,
    }
    _history_add(entry)
    log.info("Profile %s queued for %s (%s) by %s", body.profile_code, dev_eui, r.id, caller)
    return entry


# ---------- what the device / the frame log should show ----------
def _activation(c: dict, dev_eui: str):
    with _channel(c) as ch:
        return api.DeviceServiceStub(ch).GetActivation(api.GetDeviceActivationRequest(dev_eui=dev_eui),
                                                       metadata=_meta(c), timeout=TIMEOUT).device_activation


def _frm_crypt(app_s_key: str, dev_addr: str, f_cnt: int, data: bytes) -> bytes:
    """LoRaWAN FRMPayload encryption for a downlink (encrypt and decrypt are the same XOR).
    A_i = 0x01 | 4 x 0x00 | Dir=1 | DevAddr (LE) | FCnt (LE, 32-bit) | 0x00 | i."""
    key, addr = bytes.fromhex(app_s_key), bytes.fromhex(dev_addr)[::-1]
    out = b""
    for i in range(1, (len(data) + 15) // 16 + 1):
        a = bytes([1, 0, 0, 0, 0, 1]) + addr + (f_cnt & 0xFFFFFFFF).to_bytes(4, "little") + bytes([0, i])
        s = Cipher(algorithms.AES(key), modes.ECB()).encryptor().update(a)
        out += bytes(x ^ y for x, y in zip(data[(i - 1) * 16:i * 16], s))
    return out


def _next_f_cnt(act) -> int:
    # LoRaWAN 1.1 counts application downlinks in AFCntDown; 1.0.x uses one NFCntDown for everything.
    return act.a_f_cnt_down if act.a_f_cnt_down else act.n_f_cnt_down


def _last_upload(dev_eui: str) -> dict | None:
    hist, _ = _history(dev_eui)
    return next((h for h in hist if h.get("kind") == "profile"), None)


@router.get("/expected")
def expected(device: str = Query(min_length=1, max_length=128),
             profile_code: int = Query(ge=1000, le=9999),
             authorization: str | None = Header(default=None)):
    """Plaintext the device receives, and the encrypted frm_payload the frame log should show
    if this is the device's next downlink. Session keys never leave the server."""
    _caller_id(authorization)
    c = _cfg()
    _require(c)
    plain = profile_code.to_bytes(2, "big")
    try:
        dev_eui, dev_name = _resolve(c, device)
        act = _activation(c, dev_eui)
    except grpc.RpcError as e:
        raise _grpc_error(e)
    out = {"device": dev_name, "dev_eui": dev_eui, "profile_code": profile_code, "f_port": c["profile_f_port"],
           "plaintext_hex": plain.hex(), "dev_addr": act.dev_addr or None}
    if act.dev_addr and act.app_s_key:
        n = _next_f_cnt(act)
        out.update({"next_f_cnt": n, "encrypted_next_hex": _frm_crypt(act.app_s_key, act.dev_addr, n, plain).hex()})
    return out


class VerifyIn(BaseModel):
    device: str = Field(min_length=1, max_length=128)
    f_cnt: int = Field(ge=0, le=0xFFFFFFFF)            # f_cnt shown in ChirpStack's frame log
    frm_payload: str = Field(min_length=2, max_length=512)  # hex as shown, e.g. "ee9f"


@router.post("/verify")
def verify(body: VerifyIn, authorization: str | None = Header(default=None)):
    """Decrypt a downlink frm_payload from the frame log and compare it with the last profile upload."""
    _caller_id(authorization)
    c = _cfg()
    _require(c)
    h = re.sub(r"[\s:]", "", body.frm_payload)
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2})+", h):
        raise HTTPException(400, "frm_payload must be hex, e.g. ee9f.")
    try:
        dev_eui, dev_name = _resolve(c, body.device)
        act = _activation(c, dev_eui)
    except grpc.RpcError as e:
        raise _grpc_error(e)
    if not (act.dev_addr and act.app_s_key):
        raise HTTPException(409, "The device has no active session in ChirpStack (not joined yet).")
    plain = _frm_crypt(act.app_s_key, act.dev_addr, body.f_cnt, bytes.fromhex(h))
    code = int.from_bytes(plain, "big") if len(plain) == 2 else None
    last = _last_upload(dev_eui)
    return {"device": dev_name, "dev_eui": dev_eui, "dev_addr": act.dev_addr, "f_cnt": body.f_cnt,
            "plaintext_hex": plain.hex(), "profile_code": code if code and 1000 <= code <= 9999 else None,
            "last_upload_code": last.get("profile_code") if last else None,
            "matches_last_upload": bool(last and code == last.get("profile_code"))}


@router.get("/queue")
def queue(device: str = Query(min_length=1, max_length=128), authorization: str | None = Header(default=None)):
    _caller_id(authorization)
    c = _cfg()
    _require(c)
    try:
        dev_eui, name = _resolve(c, device)
        with _channel(c) as ch:
            r = api.DeviceServiceStub(ch).GetQueue(api.GetDeviceQueueItemsRequest(dev_eui=dev_eui),
                                                   metadata=_meta(c), timeout=TIMEOUT)
    except grpc.RpcError as e:
        raise _grpc_error(e)
    items = [{"id": q.id, "f_port": q.f_port, "confirmed": q.confirmed, "hex": q.data.hex(),
              "is_pending": q.is_pending, "f_cnt_down": q.f_cnt_down, "expires_at": _ts(q.expires_at)}
             for q in r.result]
    by_id = {q["id"]: q for q in items}
    history, flushed = _history(dev_eui)
    for h in history:
        q = by_id.get(h["id"])
        if q:
            h["status"] = "awaiting ack" if q["is_pending"] else "queued"
        elif h["id"] in flushed:
            h["status"] = "cancelled"
        else:  # left the queue without a flush: ChirpStack sent it to the device
            h["status"] = "sent"
    return {"dev_eui": dev_eui, "device": name, "queue": items, "history": history}


@router.delete("/queue")
def flush(device: str = Query(min_length=1, max_length=128), authorization: str | None = Header(default=None)):
    caller = _caller_id(authorization)
    c = _cfg()
    _require(c)
    try:
        dev_eui, _ = _resolve(c, device)
        with _channel(c) as ch:
            stub = api.DeviceServiceStub(ch)
            ids = [q.id for q in stub.GetQueue(api.GetDeviceQueueItemsRequest(dev_eui=dev_eui),
                                               metadata=_meta(c), timeout=TIMEOUT).result]
            stub.FlushQueue(api.FlushDeviceQueueRequest(dev_eui=dev_eui), metadata=_meta(c), timeout=TIMEOUT)
    except grpc.RpcError as e:
        raise _grpc_error(e)
    _history_add({"type": "flush", "at": datetime.now(timezone.utc).isoformat(), "by": caller,
                  "dev_eui": dev_eui, "ids": ids})
    log.info("Queue flushed for %s by %s (%d items)", dev_eui, caller, len(ids))
    return {"ok": True}
