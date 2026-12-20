from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.customer_cache import listing_revalidate as mod


class _Table:
    def __init__(self, data: dict | None):
        self._data = data

    def select(self, *_a):
        return self

    def eq(self, *_a):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        return SimpleNamespace(data=self._data)


class _Client:
    def __init__(self, tables: dict[str, dict | None]):
        self.client = self
        self._tables = tables

    def table(self, name: str):
        return _Table(self._tables.get(name))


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
    class Boom:
        client = None

        def table(self, *_a):
            raise RuntimeError("db down")

    boom = Boom()
    boom.client = boom
    with patch.object(mod, "revalidate_customer_cache", new=AsyncMock()) as call:
        asyncio.run(mod.revalidate_listing_change(boom, listing_id="L1", product_id="P1"))
    assert call.call_args.kwargs["tags"] == ["listing:L1", "catalog-listings", "products"]
