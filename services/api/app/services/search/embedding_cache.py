"""In-process cache of query vectors, so a repeated search does not wait for the provider.

Keys include the fetcher that produced the vector, so a replaced fetcher never reads
another one's answers. Only successful vectors are stored.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable

Fetcher = Callable[[str], Awaitable[list[float] | None]]

MAX_ENTRIES = 512
TTL_SECONDS = 3600.0

_entries: OrderedDict[tuple[Fetcher, str], tuple[float, list[float]]] = OrderedDict()


def cached_fetcher(fetcher: Fetcher) -> Fetcher:
    """Wrap ``fetcher`` with the cache (event-loop use only, so no lock)."""

    async def fetch(query: str) -> list[float] | None:
        key = (fetcher, query)
        entry = _entries.get(key)
        if entry is not None and entry[0] > time.monotonic():
            _entries.move_to_end(key)
            return entry[1]
        embedding = await fetcher(query)
        if embedding is not None:
            _entries[key] = (time.monotonic() + TTL_SECONDS, embedding)
            _entries.move_to_end(key)
            while len(_entries) > MAX_ENTRIES:
                _entries.popitem(last=False)
        return embedding

    return fetch
