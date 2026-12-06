"""Process-local TTL memo for anonymous public read models (no network hop).

Only for data that is identical for every shopper and tolerates ~30 s staleness
(product page, related, comparison). Never use for per-user, cart, checkout, stock
reservation or any money decision: those must read live rows.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Final

_MAX_ENTRIES: Final = 512
_lock = threading.Lock()
_entries: dict[str, tuple[float, Any]] = {}


def get_local(key: str) -> Any | None:
    now = time.monotonic()
    with _lock:
        entry = _entries.get(key)
        if entry is None:
            return None
        if entry[0] <= now:
            del _entries[key]
            return None
        return entry[1]


def set_local(key: str, value: Any, *, ttl_seconds: float) -> None:
    now = time.monotonic()
    with _lock:
        if len(_entries) >= _MAX_ENTRIES:
            for stale in [k for k, (exp, _) in _entries.items() if exp <= now]:
                del _entries[stale]
            if len(_entries) >= _MAX_ENTRIES:
                _entries.clear()
        _entries[key] = (now + ttl_seconds, value)


def clear_local() -> None:
    with _lock:
        _entries.clear()
