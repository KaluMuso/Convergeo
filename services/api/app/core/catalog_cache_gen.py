"""Generation token for the catalog candidate cache.

Bumping the token makes every cached candidate list unreachable at once, so a vendor change
shows up without waiting for the TTL. The token lives in the shared TTL store (Upstash when
configured); with the in-memory store only the current worker sees the bump.
"""

from __future__ import annotations

import time
from typing import Final

from app.core.ttl_cache import get_cached_json, set_cached_json

_GEN_KEY: Final = "catalog:candidates:gen"
_GEN_TTL_SECONDS: Final = 86_400


def current_generation() -> str:
    value = get_cached_json(_GEN_KEY)
    return str(value) if value is not None else "0"


def bump_generation() -> None:
    set_cached_json(_GEN_KEY, time.time_ns(), ttl_seconds=_GEN_TTL_SECONDS)
