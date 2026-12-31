"""Run with: .venv\\Scripts\\python -m backend  (add --reload for development)."""
import sys
from pathlib import Path

import uvicorn

from .settings import get_settings

if __name__ == "__main__":
    s = get_settings()
    # proxy_headers: behind Fly's proxy, take client IP / https scheme from X-Forwarded-*.
    # Reload watches backend/ only (not .venv/ or logs/); public/ is served fresh without a reload.
    uvicorn.run("backend.main:app", host=s.host, port=s.port, reload="--reload" in sys.argv,
                reload_dirs=[str(Path(__file__).resolve().parent)],
                proxy_headers=True, forwarded_allow_ips="*")
