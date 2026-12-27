"""Concurrency / partial-failure tests for the homepage discovery BFF."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.routers.catalog import CatalogListResponse, FacetCounts
from app.routers.directory import DirectoryFacets, DirectoryListResponse
from app.services.discovery import home as home_mod
from app.services.discovery.home import SECTION_TIMEOUT_SECONDS, build_home_feed


def _empty_catalog() -> CatalogListResponse:
    return CatalogListResponse(items=[], facets=FacetCounts(), total=0, next_cursor=None)


def _empty_directory() -> DirectoryListResponse:
    return DirectoryListResponse(
        items=[],
        facets=DirectoryFacets(),
        total=0,
        page=1,
        page_size=6,
    )


@pytest.mark.asyncio
async def test_home_feed_fans_out_concurrently(monkeypatch: pytest.MonkeyPatch) -> None:
    """All five section reads must be in flight at once, however slow the runner is."""

    # A serial or partly serial fan-out never fills the barrier, so it breaks.
    # Keep this below the section timeout, or a parked thread can join a later batch.
    barrier = threading.Barrier(5, timeout=2)
    met: list[int] = []

    def _wait_for_the_others() -> None:
        met.append(barrier.wait())

    def _held_catalog(*_a: Any, **_k: Any) -> CatalogListResponse:
        _wait_for_the_others()
        return _empty_catalog()

    def _held_services(*_a: Any, **_k: Any) -> Any:
        _wait_for_the_others()

        class _Resp:
            items: list[Any] = []

        return _Resp()

    def _held_vendors(*_a: Any, **_k: Any) -> DirectoryListResponse:
        _wait_for_the_others()
        return _empty_directory()

    monkeypatch.setattr(home_mod, "list_catalog", _held_catalog)
    monkeypatch.setattr(home_mod, "build_browse_response", _held_services)
    monkeypatch.setattr(home_mod, "list_directory_vendors", _held_vendors)
    monkeypatch.setattr(home_mod, "fetch_trending_listings", lambda *_a, **_k: [])
    monkeypatch.setattr(home_mod, "get_cached_json", lambda *_a, **_k: None)
    monkeypatch.setattr(home_mod, "set_cached_json", lambda *_a, **_k: None)

    payload = await build_home_feed(
        MagicMock(),
        department_paths=["electronics", "fashion"],
        trending_limit=0,
        use_cache=False,
    )

    assert sorted(met) == [0, 1, 2, 3, 4], "expected five section reads to overlap"
    assert payload.newest.total == 0
    assert payload.services == []
    assert payload.vendors.total == 0


@pytest.mark.asyncio
async def test_home_feed_partial_failure_omits_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _ok_catalog(*_a: Any, **_k: Any) -> CatalogListResponse:
        return CatalogListResponse(
            items=[],
            facets=FacetCounts(),
            total=0,
            next_cursor=None,
        )

    def _boom_services(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("services down")

    monkeypatch.setattr(home_mod, "list_catalog", _ok_catalog)
    monkeypatch.setattr(home_mod, "build_browse_response", _boom_services)
    monkeypatch.setattr(home_mod, "list_directory_vendors", lambda *_a, **_k: _empty_directory())
    monkeypatch.setattr(home_mod, "fetch_trending_listings", lambda *_a, **_k: [])
    monkeypatch.setattr(home_mod, "get_cached_json", lambda *_a, **_k: None)
    monkeypatch.setattr(home_mod, "set_cached_json", lambda *_a, **_k: None)

    payload = await build_home_feed(
        MagicMock(),
        department_paths=[],
        trending_limit=0,
        use_cache=False,
    )
    assert payload.services == []
    assert payload.vendors.page_size == 6


@pytest.mark.asyncio
async def test_home_feed_section_timeout_returns_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _hang(*_a: Any, **_k: Any) -> CatalogListResponse:
        time.sleep(SECTION_TIMEOUT_SECONDS + 1.5)
        return _empty_catalog()

    monkeypatch.setattr(home_mod, "list_catalog", _hang)
    monkeypatch.setattr(
        home_mod,
        "build_browse_response",
        lambda *_a, **_k: type("R", (), {"items": []})(),
    )
    monkeypatch.setattr(home_mod, "list_directory_vendors", lambda *_a, **_k: _empty_directory())
    monkeypatch.setattr(home_mod, "fetch_trending_listings", lambda *_a, **_k: [])
    monkeypatch.setattr(home_mod, "get_cached_json", lambda *_a, **_k: None)
    monkeypatch.setattr(home_mod, "set_cached_json", lambda *_a, **_k: None)

    async def _fast_section(label: str, fn: Any, *, fallback: Any, timeout: float = 0.05) -> Any:
        try:
            return await asyncio.wait_for(asyncio.to_thread(fn), timeout=timeout)
        except Exception:
            return fallback

    monkeypatch.setattr(home_mod, "_run_section", _fast_section)

    t0 = time.perf_counter()
    payload = await build_home_feed(
        MagicMock(),
        department_paths=[],
        trending_limit=0,
        use_cache=False,
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < SECTION_TIMEOUT_SECONDS
    assert payload.newest.items == []
