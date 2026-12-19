"""Every (method, path) is registered once (issue #1652)."""

from __future__ import annotations

import collections

from app.main import create_app, discover_routers
from fastapi.routing import APIRoute


def test_discover_routers_returns_each_router_object_once() -> None:
    routers = discover_routers()
    assert len(routers) == len({id(r) for r in routers})


def test_no_method_path_registered_twice() -> None:
    counts: collections.Counter[tuple[str, str]] = collections.Counter()
    for route in create_app().routes:
        if isinstance(route, APIRoute):
            for method in route.methods or set():
                counts[(method, route.path)] += 1
    dupes = {k: v for k, v in counts.items() if v > 1}
    assert not dupes, dupes
