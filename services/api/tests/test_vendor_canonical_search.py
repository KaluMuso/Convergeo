"""Vendor catalogue lookup must find products that have no active offer yet.

Regression: "A4 Copy Paper Ream" existed (active, only a paused listing) but the
vendor "find it" box said Not found, because /search/suggest drops offer-less
products. The vendor then created a duplicate.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.routers.vendor_listings import search_canonical_products
from app.services.search import run_suggest
from tests.test_search import FakeRpcResponse, FakeSupabaseClient, _EmptyTableQuery, _hit

ACTIVE_ID = UUID("a0000146-0000-4000-8000-000000000001")
PENDING_ID = UUID("e02334fb-10ae-427b-8687-fbcab22ad6c0")


def _handler(name: str, params: dict[str, Any]) -> list[Any]:
    if name == "expand_search_terms":
        return [str(params.get("p_query", ""))]
    if name != "search_rrf":
        return []
    return [
        _hit(entity_id=ACTIVE_ID, title="A4 Copy Paper Ream", price_min_ngwee=None),
        _hit(entity_id=PENDING_ID, title="A4 Copy Paper Ream (pending)", price_min_ngwee=None),
    ]


class _Table(_EmptyTableQuery):
    def __init__(self, name: str) -> None:
        self._name = name

    def execute(self) -> FakeRpcResponse:
        if self._name == "products":
            return FakeRpcResponse([{"id": str(ACTIVE_ID), "slug": "a4-paper-ream"}])
        return FakeRpcResponse([])


class _Client(FakeSupabaseClient):
    def table(self, name: str) -> _Table:  # type: ignore[override]
        return _Table(name)


class _Service:
    def __init__(self) -> None:
        self.client = _Client(_handler)


def test_public_suggest_still_hides_offerless_products() -> None:
    assert run_suggest(_Client(_handler), query="A4 Copy Paper").suggestions == []


def test_run_suggest_can_include_offerless_products() -> None:
    titles = [
        s.title
        for s in run_suggest(
            _Client(_handler), query="A4 Copy Paper", include_offerless=True
        ).suggestions
    ]
    assert "A4 Copy Paper Ream" in titles


def test_vendor_canonical_search_finds_offerless_active_product_only() -> None:
    result = search_canonical_products(
        q="A4 Copy Paper Ream",
        _current_user=None,  # type: ignore[arg-type]
        service_client=_Service(),  # type: ignore[arg-type]
        limit=8,
    )
    assert [s.entity_id for s in result.suggestions] == [str(ACTIVE_ID)]
