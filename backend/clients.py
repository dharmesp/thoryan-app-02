"""Cached Supabase clients. Neither keeps a browser-style session."""
from functools import lru_cache

from supabase import Client, ClientOptions, create_client

from . import config_store
from .settings import get_settings

_OPTIONS = dict(auto_refresh_token=False, persist_session=False)


@lru_cache
def public_client() -> Client:
    """Publishable-key client, used only to verify caller access tokens."""
    s = get_settings()
    return create_client(s.supabase_url, s.publishable_key, ClientOptions(**_OPTIONS))


@lru_cache
def admin_client() -> Client:
    """Secret/service-role client. Bypasses RLS: use only after authorization checks."""
    s = get_settings()
    return create_client(s.supabase_url, s.secret_key, ClientOptions(**_OPTIONS))


def _reset_clients():
    public_client.cache_clear()
    admin_client.cache_clear()


config_store.on_change(_reset_clients)
