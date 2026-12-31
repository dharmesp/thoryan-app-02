"""Server settings that can be edited from the Settings pages.

Defaults come from environment variables: the project .env locally, Fly secrets / fly.toml [env]
in production. Edits saved from the pages are layered on top:

- DATA_DIR set (Fly: /data, a mounted volume): saved to DATA_DIR/settings.json, which survives deploys.
- DATA_DIR not set (local): written into the project .env.

Saved values are copied into os.environ, so code that reads os.getenv() sees them at once, and
listeners (cached settings, Supabase clients, CORS) are told to refresh.
"""
import json
import logging
import os
import threading
from pathlib import Path
from typing import Callable

from dotenv import set_key

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"

log = logging.getLogger("ampminer.settings")
_lock = threading.Lock()
_listeners: list[Callable[[], None]] = []

# Every setting a page may change. Secrets are write-only: never returned to the browser.
EDITABLE = {
    "SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SECRET_KEY", "TELEMETRY_TABLE", "ALLOWED_ORIGINS",
    "SETTINGS_ADMINS",
    "CHIRPSTACK_ADDRESS", "CHIRPSTACK_API_KEY", "CHIRPSTACK_APPLICATION_ID", "CHIRPSTACK_TLS",
    "CHIRPSTACK_PROFILE_FPORT",
}
SECRET = {"SUPABASE_SECRET_KEY", "CHIRPSTACK_API_KEY"}


def data_dir() -> Path | None:
    d = os.getenv("DATA_DIR", "").strip()
    return Path(d) if d else None


def settings_file() -> Path | None:
    d = data_dir()
    return d / "settings.json" if d else None


def storage_label() -> str:
    f = settings_file()
    return f"volume file {f}" if f else "project .env"


def _read_file() -> dict:
    f = settings_file()
    if not f or not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return {k: str(v) for k, v in data.items() if k in EDITABLE} if isinstance(data, dict) else {}
    except (OSError, ValueError) as e:
        log.error("Cannot read %s: %s", f, e)
        return {}


def apply_saved() -> None:
    """At startup: put values saved on the volume over the environment defaults."""
    os.environ.update(_read_file())


def overridden() -> set[str]:
    """Names whose current value was saved from a page (volume mode only; locally .env is the default)."""
    return set(_read_file())


def on_change(fn: Callable[[], None]) -> None:
    _listeners.append(fn)


def save(values: dict[str, str]) -> None:
    unknown = set(values) - EDITABLE
    if unknown:
        raise ValueError(f"Not editable: {', '.join(sorted(unknown))}")
    for k, v in values.items():
        if any(ord(ch) < 32 for ch in v):
            raise ValueError(f"{k} contains control characters.")
    with _lock:
        f = settings_file()
        if f:
            current = _read_file()
            current.update(values)
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
            tmp.replace(f)  # atomic on the same filesystem
        else:
            ENV_FILE.touch(exist_ok=True)
            for k, v in values.items():
                set_key(str(ENV_FILE), k, v, quote_mode="never")
        os.environ.update(values)
    log.info("Settings saved (%s): %s", storage_label(), ", ".join(sorted(values)))
    for fn in _listeners:
        try:
            fn()
        except Exception:
            log.exception("Settings listener failed")


def admins() -> set[str]:
    return {e.strip().lower() for e in os.getenv("SETTINGS_ADMINS", "").split(",") if e.strip()}
