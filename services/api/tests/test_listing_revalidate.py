from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.customer_cache import listing_revalidate as mod


class _Table:
    def __init__(self, data: dict[str, object] | None) -> None:
        self._data = data

    def select(self, *_a: object) -> _Table:
        return self

    def eq(self, *_a: object) -> _Table:
        return self

    def maybe_single(self) -> _Table:
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=self._data)


class _Client:
    def __init__(self, tables: dict[str, dict[str, object] | None]) -> None:
        self.client = self
        self._tables = tables

    def table(self, name: str) -> _Table:
        return _Table(self._tables.get(name))


class _Boom:
    def __init__(self) -> None:
        self.client = self

    def table(self, *_a: object) -> _Table:
        raise RuntimeError("db down")


def test_tags_include_product_slug_and_catalog() -> None:
    tags = mod.listing_change_tags(listing_id="L1", product_slug="a4-paper-ream")
    assert tags == ["listing:L1", "catalog-listings", "products", "product:a4-paper-ream"]


def test_stock_change_resolves_slug_via_listing() -> None:
    client = _Client(
        {"vendor_listings": {"product_id": "P1"}, "products": {"slug": "a4-paper-ream"}}
    )
    with patch.object(mod, "revalidate_customer_cache", new=AsyncMock()) as call:
        asyncio.run(mod.revalidate_listing_change(client, listing_id="L1", product_id=None))
    assert "product:a4-paper-ream" in call.call_args.kwargs["tags"]


def test_lookup_failure_never_raises_and_still_refreshes_listing_tags() -> None:
    boom = _Boom()
    with patch.object(mod, "revalidate_customer_cache", new=AsyncMock()) as call:
        asyncio.run(mod.revalidate_listing_change(boom, listing_id="L1", product_id="P1"))
    assert call.call_args.kwargs["tags"] == ["listing:L1", "catalog-listings", "products"]


def test_api_read_caches_are_invalidated_before_customer_refresh() -> None:
    order: list[str] = []
    with (
        patch("app.routers.products.clear_local", side_effect=lambda: order.append("local")),
        patch.object(mod, "bump_generation", side_effect=lambda: order.append("gen")),
        patch.object(
            mod,
            "revalidate_customer_cache",
            new=AsyncMock(side_effect=lambda **_k: order.append("customer")),
        ),
    ):
        asyncio.run(mod.revalidate_listing_change(_Client({}), listing_id="L1", product_id=None))
    assert order == ["local", "gen", "customer"]


def test_bumping_generation_changes_catalog_cache_key() -> None:
    from app.core import catalog_cache_gen as gen
    from app.core.ttl_cache import clear_ttl_cache_store

    clear_ttl_cache_store()
    before = gen.current_generation()
    gen.bump_generation()
    assert gen.current_generation() != before


def test_in_memory_store_drops_expired_entries_on_write() -> None:
    from unittest.mock import patch as _patch

    from app.core.ttl_cache import InMemoryTtlCacheStore

    store = InMemoryTtlCacheStore()
    with _patch("app.core.ttl_cache.time.monotonic", return_value=0.0):
        store.set_json("old-generation", [1], ttl_seconds=45)
    with _patch("app.core.ttl_cache.time.monotonic", return_value=100.0):
        store.set_json("new-generation", [2], ttl_seconds=45)
    assert "old-generation" not in store._entries


def test_build_lock_is_shared_across_generations() -> None:
    from app.routers.catalog import _candidate_build_lock

    first = _candidate_build_lock("catalog:candidates:v1:111:abcd")
    second = _candidate_build_lock("catalog:candidates:v1:222:abcd")
    assert first is second


def test_blocking_work_runs_off_the_event_loop() -> None:
    import threading

    seen: list[int] = []

    def fake_invalidate(*_a: object) -> None:
        seen.append(threading.get_ident())
        return None

    async def run() -> int:
        loop_thread = threading.get_ident()
        with (
            patch.object(mod, "_invalidate_api_caches_and_resolve_slug", fake_invalidate),
            patch.object(mod, "revalidate_customer_cache", new=AsyncMock()),
        ):
            await mod.revalidate_listing_change(_Client({}), listing_id="L1", product_id=None)
        return loop_thread

    loop_thread = asyncio.run(run())
    assert seen and seen[0] != loop_thread


class _ListTable:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows
        self._ids: list[str] = []

    def select(self, *_a: object) -> _ListTable:
        return self

    def in_(self, _column: str, ids: list[str]) -> _ListTable:
        self._ids = ids
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=[r for r in self._rows if r["id"] in self._ids])


class _ListClient:
    def __init__(self) -> None:
        self.client = self

    def table(self, name: str) -> _ListTable:
        if name == "vendor_listings":
            return _ListTable([{"id": f"L{i}", "product_id": "P1"} for i in range(60)])
        return _ListTable([{"id": "P1", "slug": "a4-paper-ream"}])


def test_bulk_change_sends_one_refresh_for_every_listing() -> None:
    ids = [f"L{i}" for i in range(60)]
    with patch.object(mod, "revalidate_customer_cache", new=AsyncMock()) as call:
        asyncio.run(mod.revalidate_listings_change(_ListClient(), listing_ids=ids))
    assert call.await_count == 1
    tags = call.call_args.kwargs["tags"]
    assert {f"listing:{i}" for i in ids} <= set(tags)
    assert tags.count("product:a4-paper-ream") == 1


def test_bulk_lookup_failure_still_refreshes_listing_tags() -> None:
    with patch.object(mod, "revalidate_customer_cache", new=AsyncMock()) as call:
        asyncio.run(mod.revalidate_listings_change(_Boom(), listing_ids=["L1"]))
    assert call.call_args.kwargs["tags"] == ["listing:L1", "catalog-listings", "products"]
