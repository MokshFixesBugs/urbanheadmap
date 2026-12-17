"""Shared SlowAPI rate-limiter singleton and client IP extraction."""
from __future__ import annotations

from fastapi import Request
from slowapi import Limiter


def _client_ip(request: Request) -> str:
    """Return client IP (populated from X-Forwarded-For when Uvicorn --proxy-headers is enabled)."""
    return request.client.host if request.client else "127.0.0.1"


limiter = Limiter(key_func=_client_ip, default_limits=["120/minute"])


def sync_limiter_config(enabled: bool) -> Limiter:
    """Sync runtime limiter state without mutating private LimitGroup lists."""
    limiter.enabled = bool(enabled)
    try:
        limiter.reset()
    except AttributeError:
        pass
    return limiter
