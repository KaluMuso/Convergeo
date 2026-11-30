"""PERF: blocking cache / Supabase I/O must never run on the asyncio event loop."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core import ttl_cache
from app.main import create_app
from fastapi.testclient import TestClient


def test_upstash_store_is_reused_and_pooled(monkeypatch: pytest.MonkeyPatch) -> None:
    """One keep-alive client for all cache calls (no TLS handshake per command)."""
    ttl_cache.clear_ttl_cache_store()
    settings = MagicMock()
    settings.upstash_redis_rest_url = "https://example.invalid"
    settings.upstash_redis_rest_token = "test-not-a-real-token-000"  # noqa: S105
    first = ttl_cache._resolve_store(settings)
    second = ttl_cache._resolve_store(settings)
    assert first is second
    assert isinstance(first, ttl_cache.UpstashTtlCacheStore)
    assert isinstance(second, ttl_cache.UpstashTtlCacheStore)
    assert first._http is second._http  # noqa: SLF001

    settings.upstash_redis_rest_token = "test-not-a-real-token-111"  # noqa: S105
    assert ttl_cache._resolve_store(settings) is not first  # credentials rotate → new store
    ttl_cache.clear_ttl_cache_store()


def test_upstash_store_posts_through_pooled_client(monkeypatch: pytest.MonkeyPatch) -> None:
    ttl_cache.clear_ttl_cache_store()
    store = ttl_cache.UpstashTtlCacheStore(
        rest_url="https://example.invalid",
        rest_token="test-not-a-real-token-000",  # noqa: S106
    )
    seen: list[str] = []

    def fake_post(url: str, **_kwargs: Any) -> Any:
        seen.append(url)
        response = MagicMock()
        response.json.return_value = {"result": '{"a":1}'}
        return response

    monkeypatch.setattr(store._http, "post", fake_post)  # noqa: SLF001
    assert store.get_json("k") == {"a": 1}
    assert seen == ["https://example.invalid/get/k"]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    wrapper = MagicMock()
    wrapper.client = MagicMock()
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    return TestClient(create_app(), raise_server_exceptions=False)


def test_home_feed_blocking_calls_run_off_the_event_loop(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, bool] = {}

    def record(name: str, ret: Any = None) -> Any:
        def inner(*_a: Any, **_k: Any) -> Any:
            seen[name] = _on_event_loop()
            return ret

        return inner

    monkeypatch.setattr("app.routers.home_feed._rate_limit", record("rate_limit"))
    monkeypatch.setattr("app.routers.home_feed.get_cached_json", record("cache_get"))
    monkeypatch.setattr("app.routers.home_feed.build_feed_page", lambda *a, **k: _empty_page())
    monkeypatch.setattr("app.routers.home_feed._attach_offer_badges", lambda *a, **k: None)
    monkeypatch.setattr("app.routers.home_feed.set_cached_json", record("cache_set"))
    assert client.get("/home/feed").status_code == 200
    assert set(seen) == {"rate_limit", "cache_get", "cache_set"}
    assert not any(seen.values()), seen


def test_catalog_listings_build_runs_off_the_event_loop(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers import catalog

    seen: list[bool] = []
    real = catalog.list_catalog

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(_on_event_loop())
        return real(*args, **kwargs)

    monkeypatch.setattr(catalog, "list_catalog", spy)
    monkeypatch.setattr(catalog, "_build_candidates_cached", lambda _c, _p: [])
    assert client.get("/catalog/listings").status_code == 200
    assert seen
    assert seen == [False]


def _on_event_loop() -> bool:
    """True when called synchronously from a thread that is running the event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def _empty_page() -> Any:
    from app.services.home_feed.models import HomeFeedPage

    return HomeFeedPage(sections=[], next_cursor=None)
