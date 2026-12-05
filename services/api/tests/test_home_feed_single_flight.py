"""Cold-cache herd guard for GET /home/feed and public PDP cache headers (Postgres-free)."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from app.main import create_app
from app.services.home_feed.models import HomeFeedPage


@pytest.fixture
def feed_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    import app.deps as deps
    import app.routers.home_feed as hf

    store: dict[str, Any] = {}
    state = {"builds": 0}

    def build(*_a: Any, **_k: Any) -> HomeFeedPage:
        state["builds"] += 1
        time.sleep(0.3)  # heavy cache-miss build
        return HomeFeedPage(sections=[], next_cursor=None)

    wrapper = MagicMock()
    wrapper.client = MagicMock()
    monkeypatch.setattr(deps, "get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr(hf, "_rate_limit", lambda *_a, **_k: None)
    monkeypatch.setattr(hf, "get_cached_json", lambda key: store.get(key))
    monkeypatch.setattr(hf, "set_cached_json", lambda key, val, **_k: store.__setitem__(key, val))
    monkeypatch.setattr(hf, "build_feed_page", build)
    monkeypatch.setattr(hf, "_attach_offer_badges", lambda *_a, **_k: None)
    hf._BUILD_LOCKS.clear()
    return state


def test_concurrent_cold_misses_build_once(feed_env: dict[str, Any]) -> None:
    async def run() -> list[httpx.Response]:
        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return list(await asyncio.gather(*[client.get("/home/feed") for _ in range(8)]))

    responses = asyncio.run(run())
    assert [r.status_code for r in responses] == [200] * 8
    assert feed_env["builds"] == 1
    assert all("s-maxage=30" in r.headers["cache-control"] for r in responses)
