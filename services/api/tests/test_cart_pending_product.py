"""A listing whose canonical product is not approved must not be purchasable.

A vendor can publish a listing against a new product that is still pending
moderation. The product page and search hide it; cart add, cart read and
checkout (all via `app.services.cart.store`) must refuse it as well.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.services.cart import store
from app.services.cart.read_path import prepare_cart_items_for_read

LISTING = "30303030-3030-4030-8030-303030303030"
VENDOR = "40404040-4040-4040-8040-404040404040"


def _listing(product: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "id": LISTING,
        "vendor_id": VENDOR,
        "price_ngwee": 12_000,
        "wholesale": False,
        "price_tiers": None,
        "status": "active",
        "title_override": "Canvas tote bag",
        "products": product,
    }


def _stored_line() -> dict[str, Any]:
    return {
        "id": "line-1",
        "listing_id": LISTING,
        "qty": 1,
        "unit_price_ngwee": 12_000,
        "wholesale": False,
    }


def _service_returning(row: dict[str, Any]) -> Any:
    class FakeListings:
        def select(self, *_a: Any, **_k: Any) -> FakeListings:
            return self

        def eq(self, *_a: Any, **_k: Any) -> FakeListings:
            return self

        def limit(self, *_a: Any, **_k: Any) -> FakeListings:
            return self

        def execute(self) -> MagicMock:
            return MagicMock(data=[row])

    class FakeVendors:
        def select(self, *_a: Any, **_k: Any) -> FakeVendors:
            return self

        def in_(self, _field: str, ids: list[str]) -> FakeVendors:
            self._ids = ids
            return self

        def execute(self) -> MagicMock:
            return MagicMock(data=[{"id": vid, "status": "active"} for vid in self._ids])

    service = MagicMock()
    service.client.table.side_effect = lambda name: (
        FakeVendors() if name == "vendors" else FakeListings()
    )
    return service


def _fetch(monkeypatch: pytest.MonkeyPatch, product: dict[str, Any] | None) -> dict[str, Any]:
    monkeypatch.setattr(store, "get_service_client", lambda: _service_returning(_listing(product)))
    return store.fetch_listing(LISTING)


class TestCartAddRefusesUnapprovedProduct:
    @pytest.mark.parametrize("status", ["pending_moderation", "merged"])
    def test_listing_with_unapproved_product_cannot_be_added(
        self, monkeypatch: pytest.MonkeyPatch, status: str
    ) -> None:
        with pytest.raises(AppError) as excinfo:
            _fetch(monkeypatch, {"name": "Canvas tote bag", "status": status})
        assert excinfo.value.code == "cart.listing_inactive"
        assert excinfo.value.http_status == 400

    def test_listing_with_approved_product_can_be_added(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        listing = _fetch(monkeypatch, {"name": "Canvas tote bag", "status": "active"})
        assert listing["status"] == "active"

    def test_standalone_listing_without_canonical_product_is_not_blocked_here(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Class D/E listings have no canonical product; the class release rules govern them."""
        assert _fetch(monkeypatch, None)["status"] == "active"

    def test_select_clause_includes_the_product_status(self) -> None:
        """If the embed ever drops `status`, the gate would silently stop working."""
        import inspect

        source = inspect.getsource(store)
        assert source.count("products(name, status)") == 2


class TestExistingCartLinesAreRevalidated:
    def test_line_for_pending_product_is_shown_as_unavailable(self) -> None:
        listings = {LISTING: _listing({"name": "Canvas tote bag", "status": "pending_moderation"})}
        store.apply_product_gate(listings)
        assert listings[LISTING]["status"] == store.VENDOR_UNAVAILABLE_STATUS

        prepared = prepare_cart_items_for_read([_stored_line()], listings, business_eligible=False)
        assert prepared.items == []
        assert [conflict.code for conflict in prepared.conflicts] == ["cart.listing_inactive"]

    def test_line_for_approved_product_is_kept(self) -> None:
        listings = {LISTING: _listing({"name": "Canvas tote bag", "status": "active"})}
        store.apply_product_gate(listings)
        prepared = prepare_cart_items_for_read([_stored_line()], listings, business_eligible=False)
        assert len(prepared.items) == 1
        assert prepared.conflicts == []

    def test_approval_makes_the_same_line_purchasable_again(self) -> None:
        listings = {LISTING: _listing({"name": "Canvas tote bag", "status": "pending_moderation"})}
        store.apply_product_gate(listings)
        assert listings[LISTING]["status"] != "active"
        approved = {LISTING: _listing({"name": "Canvas tote bag", "status": "active"})}
        store.apply_product_gate(approved)
        assert approved[LISTING]["status"] == "active"


class TestBulkLoaderAppliesTheGate:
    """`fetch_listings_for_items` feeds cart read, revalidate, merge and checkout."""

    def _bulk(self, monkeypatch: pytest.MonkeyPatch, product: dict[str, Any]) -> dict[str, Any]:
        from app.services.listings import variants

        class FakeListings:
            def select(self, *_a: Any, **_k: Any) -> FakeListings:
                return self

            def in_(self, *_a: Any, **_k: Any) -> FakeListings:
                return self

            def execute(self) -> MagicMock:
                return MagicMock(data=[_listing(product)])

        class FakeVendors:
            def select(self, *_a: Any, **_k: Any) -> FakeVendors:
                return self

            def in_(self, _field: str, ids: list[str]) -> FakeVendors:
                self._ids = ids
                return self

            def execute(self) -> MagicMock:
                return MagicMock(data=[{"id": vid, "status": "active"} for vid in self._ids])

        service = MagicMock()
        service.client.table.side_effect = lambda name: (
            FakeVendors() if name == "vendors" else FakeListings()
        )
        monkeypatch.setattr(store, "get_service_client", lambda: service)
        monkeypatch.setattr(variants, "load_variant_sets", lambda *_a, **_k: {})
        monkeypatch.setattr(
            variants, "overlay_listings_for_items", lambda _i, listings, _v: listings
        )
        return store.fetch_listings_for_items([_stored_line()])

    def test_pending_product_line_is_unavailable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        listings = self._bulk(
            monkeypatch, {"name": "Canvas tote bag", "status": "pending_moderation"}
        )
        assert listings[LISTING]["status"] == store.VENDOR_UNAVAILABLE_STATUS

    def test_approved_product_line_stays_active(self, monkeypatch: pytest.MonkeyPatch) -> None:
        listings = self._bulk(monkeypatch, {"name": "Canvas tote bag", "status": "active"})
        assert listings[LISTING]["status"] == "active"
