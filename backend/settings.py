"""Backend configuration loaded from the project-root .env file."""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

from . import config_store

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")
config_store.apply_saved()  # values saved from the Settings pages override the defaults


def _origins(raw: str) -> tuple[str, ...]:
    return tuple(o.strip().rstrip("/").lower() for o in raw.split(",") if o.strip())


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    publishable_key: str
    # Server-side only. Never sent to the browser.
    secret_key: str
    telemetry_table: str
    # First entry is the default invitation redirect origin.
    allowed_origins: tuple[str, ...]
    host: str
    port: int
    public_dir: Path

    @property
    def browser_configured(self) -> bool:
        return bool(self.supabase_url and self.publishable_key)

    @property
    def invite_enabled(self) -> bool:
        return self.browser_configured and bool(self.secret_key)


@lru_cache
def get_settings() -> Settings:
    """Cached; cleared whenever settings are saved from a page."""
    port = int(os.getenv("PORT", "8080"))
    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        publishable_key=os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip(),
        secret_key=os.getenv("SUPABASE_SECRET_KEY", "").strip(),
        telemetry_table=os.getenv("TELEMETRY_TABLE", "ampminer_readings").strip(),
        allowed_origins=_origins(
            os.getenv("ALLOWED_ORIGINS", f"http://localhost:{port},http://127.0.0.1:{port}")
        ),
        host=os.getenv("HOST", "127.0.0.1"),
        port=port,
        public_dir=ROOT_DIR / "public",
    )


config_store.on_change(get_settings.cache_clear)
