"""A vendor may end/pause/archive a bundle with open bookings; booked customers keep the price."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from app.services.offers import service_bookings, store
from app.services.orders.create import _booked_items_by_offer, _lock_live_offers_sql

CUSTOMER = "c0000000-0000-4000-8000-000000000001"
OFFER = "0f000000-0000-4000-8000-000000000001"
BOOKING = "b0000000-0000-4000-8000-000000000001"


class Q:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def __getattr__(self, _name: str) -> Any:
        return lambda *_a, **_k: self

    def execute(self) -> MagicMock:
        return MagicMock(data=self.rows)


class Client:
    def __init__(self, **tables: list[dict[str, Any]]) -> None:
        self.tables = tables

    def table(self, name: str) -> Q:
        return Q(self.tables.get(name, []))


def _offer_row(**over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": OFFER,
        "vendor_id": "v1",
        "offer_type": "bundle",
        "status": "archived",
        "title": "Kit",
        "starts_at": "2026-01-01T00:00:00+00:00",
        "ends_at": "2026-02-01T00:00:00+00:00",
        "bundle_pricing": "addon_percent_off",
        "addon_percent_off": 50,
        "paused_by_admin": False,
    }
    row.update(over)
    return row


def _deposit(item_id: str = BOOKING) -> dict[str, Any]:
    return {
        "id": item_id,
        "offer_id": OFFER,
        "item_kind": "service_deposit",
        "offer_snapshot": {
            "kind": "service",
            "service_id": "s1",
            "line_list_total_ngwee": 6000,
            "line_final_total_ngwee": 4000,
        },
        "orders": {
            "id": "ord-1",
            "vendor_id": "v1",
            "status": "placed",
            "customer_id": CUSTOMER,
            "checkout_groups": {"status": "completed"},
        },
    }


def test_ended_archived_and_paused_bundles_are_honoured_for_a_booked_customer() -> None:
    for status in ("active", "paused", "archived"):
        client = Client(offers=[_offer_row(status=status)], offer_items=[])
        defs = store.load_booked_bundle_rows(client, offer_ids=[OFFER])
        assert [d.id for d in defs] == [OFFER], status


def test_admin_paused_draft_and_non_bundle_offers_are_not_honoured() -> None:
    for row in (
        _offer_row(paused_by_admin=True),
        _offer_row(status="draft"),
    ):
        client = Client(offers=[row], offer_items=[])
        assert store.load_booked_bundle_rows(client, offer_ids=[OFFER]) == []
    assert store.load_booked_bundle_rows(Client(), offer_ids=[]) == []


def test_customer_open_booking_offer_ids_skips_consumed_bookings() -> None:
    open_rows = [_deposit()]
    client = Client(order_items=open_rows)
    assert service_bookings.customer_open_booking_offer_ids(client, CUSTOMER) == [OFFER]
    consumed = {
        "id": "set-1",
        "offer_id": OFFER,
        "item_kind": "product",
        "offer_snapshot": {"service_order_item_id": BOOKING},
        "orders": {"id": "ord-2", "status": "placed", "checkout_groups": {"status": "completed"}},
    }
    client = Client(order_items=[*open_rows, consumed])
    assert service_bookings.customer_open_booking_offer_ids(client, CUSTOMER) == []


def test_pricing_loads_a_booked_bundle_that_is_no_longer_live(monkeypatch: Any) -> None:
    client = Client(
        feature_flags=[{"flag": "bundles", "enabled": True}],
        platform_config=[{"key": "bundles_max_discount_pct", "value": 80}],
        offers=[_offer_row()],  # archived + past end: not live
        offer_items=[],
        order_items=[_deposit()],
    )
    offers, _cap = store.load_offers_for_pricing(client, ["v1"], customer_id=CUSTOMER) or ([], 0)
    assert [o.id for o in offers] == [OFFER]
    # Anonymous / non-booked customers never see it.
    offers, _cap = store.load_offers_for_pricing(client, ["v1"], customer_id=None) or ([], 0)
    assert offers == []


def test_placement_lock_accepts_an_ended_bundle_only_for_the_customers_own_booking() -> None:
    plain = "\n".join(_lock_live_offers_sql([OFFER], "'cust'"))
    assert "OR FALSE" in plain
    honoured = "\n".join(_lock_live_offers_sql([OFFER], "'cust'", {OFFER: {BOOKING}}))
    assert "OR FALSE" not in honoured
    assert f"b.id IN ('{BOOKING}'" in honoured or BOOKING in honoured
    assert "b.offer_id = o.id" in honoured
    assert "bo.customer_id = 'cust'" in honoured
    assert "NOT o.paused_by_admin" in honoured  # admin pause is never honoured
    assert "o.status IN ('active', 'paused', 'archived')" in honoured


def test_booked_items_by_offer_maps_consumed_bookings() -> None:
    line = MagicMock(offer_id=OFFER, offer_snapshot={"service_order_item_id": BOOKING})
    other = MagicMock(offer_id=OFFER, offer_snapshot={})
    assert _booked_items_by_offer([line, other]) == {OFFER: {BOOKING}}


def test_a_failing_booked_bundle_lookup_keeps_live_offer_pricing(monkeypatch: Any) -> None:
    def boom(*_a: Any, **_k: Any) -> list[str]:
        raise RuntimeError("db down")

    monkeypatch.setattr(service_bookings, "customer_open_booking_offer_ids", boom)
    client = Client(
        feature_flags=[{"flag": "bundles", "enabled": True}],
        platform_config=[{"key": "bundles_max_discount_pct", "value": 80}],
        offers=[_offer_row(status="active", ends_at=None)],
        offer_items=[],
    )
    loaded = store.load_offers_for_pricing(client, ["v1"], customer_id=CUSTOMER)
    assert loaded is not None
    assert [o.id for o in loaded[0]] == [OFFER]
