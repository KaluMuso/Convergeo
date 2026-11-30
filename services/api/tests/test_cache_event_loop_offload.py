"""PERF: blocking cache / Supabase I/O must never run on the asyncio event loop."""

from __future__ import annotations

import asyncio
import threading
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


def test_feed_serves_stale_copy_and_refreshes_in_background(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fresh key expired but stale copy exists: no synchronous build, one refresh."""
    from app.routers import home_feed

    stale_payload = _empty_page().model_dump(mode="json")
    store: dict[str, Any] = {}
    store[f"{home_feed.FEED_STALE_PREFIX}en:4:0:anon"] = stale_payload
    refreshed = threading.Event()
    build_calls: list[bool] = []

    def fake_build(*_a: Any, **_k: Any) -> Any:
        build_calls.append(_on_event_loop())
        refreshed.set()
        return _empty_page()

    monkeypatch.setattr(home_feed, "_rate_limit", lambda *a, **k: None)
    monkeypatch.setattr(home_feed, "get_cached_json", lambda key: store.get(key))
    monkeypatch.setattr(
        home_feed, "set_cached_json", lambda key, value, **_k: store.__setitem__(key, value)
    )
    monkeypatch.setattr(home_feed, "build_feed_page", fake_build)
    monkeypatch.setattr(home_feed, "_attach_offer_badges", lambda *a, **k: None)

    response = client.get("/home/feed")
    assert response.status_code == 200
    assert "public" in response.headers["cache-control"]
    assert refreshed.wait(5), "background refresh never ran"
    assert build_calls == [False]
    # refresh wrote both the fresh and the stale key
    assert f"{home_feed.FEED_CACHE_PREFIX}en:4:0:anon" in store


def test_feed_without_stale_copy_builds_synchronously(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers import home_feed

    store: dict[str, Any] = {}
    monkeypatch.setattr(home_feed, "_rate_limit", lambda *a, **k: None)
    monkeypatch.setattr(home_feed, "get_cached_json", lambda key: store.get(key))
    monkeypatch.setattr(
        home_feed, "set_cached_json", lambda key, value, **_k: store.__setitem__(key, value)
    )
    monkeypatch.setattr(home_feed, "build_feed_page", lambda *a, **k: _empty_page())
    monkeypatch.setattr(home_feed, "_attach_offer_badges", lambda *a, **k: None)
    assert client.get("/home/feed").status_code == 200
    assert f"{home_feed.FEED_STALE_PREFIX}en:4:0:anon" in store


def test_current_user_checks_run_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    import types

    from app.core import auth

    seen: dict[str, bool] = {}

    def fake_verify(_token: str, _settings: Any) -> dict[str, Any]:
        seen["verify"] = _on_event_loop()
        return {"sub": "00000000-0000-0000-0000-000000000001"}

    def fake_roles(_uid: str, _svc: Any) -> frozenset[str]:
        seen["roles"] = _on_event_loop()
        return frozenset({"customer"})

    monkeypatch.setattr(auth, "verify_supabase_jwt", fake_verify)
    monkeypatch.setattr(auth, "_load_user_roles", fake_roles)
    monkeypatch.setattr(auth, "get_supabase_service_client", lambda: MagicMock())
    request = MagicMock()
    request.headers = {"Authorization": "Bearer test-not-a-real-token-000"}
    request.state = types.SimpleNamespace()
    user = asyncio.run(auth.get_current_user(request, MagicMock()))
    assert user.id.endswith("1")
    assert seen == {"verify": False, "roles": False}


def test_signed_in_feed_never_reads_the_stale_anonymous_copy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types

    from app.routers import home_feed

    reads: list[str] = []
    monkeypatch.setattr(home_feed, "_rate_limit", lambda *a, **k: None)
    monkeypatch.setattr(
        home_feed, "get_current_user", _async_return(types.SimpleNamespace(id="user-1"))
    )
    monkeypatch.setattr("app.services.busy_mode.feature_paused", lambda *a, **k: False)
    monkeypatch.setattr(home_feed, "get_cached_json", lambda key: reads.append(key))
    monkeypatch.setattr(home_feed, "set_cached_json", lambda *a, **k: None)
    monkeypatch.setattr(home_feed, "build_feed_page", lambda *a, **k: _empty_page())
    monkeypatch.setattr(home_feed, "_attach_offer_badges", lambda *a, **k: None)
    response = client.get(
        "/home/feed", headers={"Authorization": "Bearer test-not-a-real-token-000"}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert not any(home_feed.FEED_STALE_PREFIX in key for key in reads)
    assert not any(key.endswith(":anon") for key in reads)


def _async_return(value: Any) -> Any:
    async def _inner(*_a: Any, **_k: Any) -> Any:
        return value

    return _inner


def test_refresh_is_single_flight_across_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers import home_feed

    started = threading.Event()
    release = threading.Event()
    builds: list[str] = []
    monkeypatch.setattr(home_feed, "_store_feed_page", lambda *a, **k: None)

    def slow_build() -> Any:
        builds.append("x")
        started.set()
        release.wait(5)
        return _empty_page()

    home_feed._refresh_feed_in_background("home:feed:v1:en:4:0:anon", slow_build)  # noqa: SLF001
    assert started.wait(5)
    home_feed._refresh_feed_in_background("home:feed:v1:en:4:0:anon", slow_build)  # noqa: SLF001
    home_feed._refresh_feed_in_background("home:feed:v1:en:4:9:anon", slow_build)  # noqa: SLF001
    release.set()
    for thread in threading.enumerate():
        if thread.name == "home-feed-refresh":
            thread.join(5)
    assert builds == ["x"]


def test_failed_refresh_keeps_stale_and_frees_the_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.routers import home_feed

    stored: list[str] = []
    monkeypatch.setattr(home_feed, "_store_feed_page", lambda key, _p: stored.append(key))

    def boom() -> Any:
        raise RuntimeError("db down")

    home_feed._refresh_feed_in_background("home:feed:v1:en:4:0:anon", boom)  # noqa: SLF001
    for thread in threading.enumerate():
        if thread.name == "home-feed-refresh":
            thread.join(5)
    assert stored == []  # nothing overwritten: the stale copy keeps serving
    # slot released → the next request can retry
    home_feed._refresh_feed_in_background("home:feed:v1:en:4:0:anon", _empty_page)  # noqa: SLF001
    for thread in threading.enumerate():
        if thread.name == "home-feed-refresh":
            thread.join(5)
    assert stored == ["home:feed:v1:en:4:0:anon"]


def test_invalid_token_still_returns_the_same_401(monkeypatch: pytest.MonkeyPatch) -> None:
    import types

    from app.core import auth
    from app.errors import AppError

    def reject(_token: str, _settings: Any) -> dict[str, Any]:
        raise AppError(code="unauthorized", message="Invalid token", http_status=401)

    monkeypatch.setattr(auth, "verify_supabase_jwt", reject)
    request = MagicMock()
    request.headers = {"Authorization": "Bearer test-not-a-real-token-000"}
    request.state = types.SimpleNamespace()
    with pytest.raises(AppError) as excinfo:
        asyncio.run(auth.get_current_user(request, MagicMock()))
    assert excinfo.value.http_status == 401
    assert excinfo.value.code == "unauthorized"
