"""W8 bundles that contain a service — engine, open-booking pricing, booking price, guards.

Pure units (no database): the money allocation is the same integer-ngwee
largest-remainder engine as for product lines; the DB side (frozen terms on the
deposit item, commission on the paid amount, one booking per set) is covered by
tests/test_offers_service_bundle_db.py.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.services.offers import apply as apply_mod
from app.services.offers import service_bookings as sb
from app.services.offers.apply import expand_priced_lines
from app.services.offers.engine import (
    OfferDef,
    OfferItemDef,
    PricingLine,
    price_cart,
)
from app.services.offers.returns_guard import assert_not_offer_gift
from app.services.orders.create import CartLineInput

VENDOR = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER_VENDOR = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
PRODUCT = "11111111-1111-4111-8111-111111111111"
PRODUCT_2 = "22222222-2222-4222-8222-222222222222"
SERVICE = "5e000000-0000-4000-8000-000000000001"
EVENT = "e0e00000-0000-4000-8000-00000000000e"
OFFER = "0ffe0000-0000-4000-8000-000000000001"
CUSTOMER = "c0000000-0000-4000-8000-000000000001"
BOOKING_ITEM = "b0000000-0000-4000-8000-0000000000b1"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)

FIXED = {"bundle_pricing": "fixed_price"}


def bundle(
    price: int | None = 60_000,
    *,
    pct: int | None = None,
    items: tuple[OfferItemDef, ...] | None = None,
) -> OfferDef:
    return OfferDef(
        id=OFFER,
        vendor_id=VENDOR,
        offer_type="bundle",
        title="Frame + shoot",
        items=items
        or (
            OfferItemDef("anchor", "product", PRODUCT),
            OfferItemDef("addon", "service", SERVICE),
        ),
        bundle_pricing="addon_percent_off" if pct is not None else "fixed_price",
        addon_percent_off=pct,
        bundle_price_ngwee=None if pct is not None else price,
    )


def product(qty: int = 1, unit: int = 40_000, key: str = "p1") -> PricingLine:
    return PricingLine(
        key=key, listing_id=PRODUCT, vendor_id=VENDOR, qty=qty, unit_price_ngwee=unit
    )


def booked(final: int, listed: int = 60_000) -> sb.PendingServiceLine:
    return sb.PendingServiceLine(
        order_item_id=BOOKING_ITEM,
        offer_id=OFFER,
        service_id=SERVICE,
        vendor_id=VENDOR,
        list_total_ngwee=listed,
        final_total_ngwee=final,
    )


# ---------------------------------------------------------------------------
# Engine: a service line prices like any other member of the set
# ---------------------------------------------------------------------------


def test_fixed_price_bundle_allocates_pro_rata_across_product_and_service() -> None:
    # list 40_000 + 60_000 = 100_000, bundle 80_000 -> discount 20_000 split 40/60.
    lines = [product(), booked(0 + 48_000).pricing_line()]
    priced = price_cart(lines, [bundle(80_000)])
    assert priced.lines["p1"].final_total_ngwee == 32_000
    assert priced.lines[f"svc:{BOOKING_ITEM}"].final_total_ngwee == 48_000
    assert priced.subtotal_ngwee == 80_000
    assert priced.applications[0].discount_ngwee == 20_000


def test_allocation_never_loses_or_invents_an_ngwee() -> None:
    for target in (99_999, 77_777, 50_001, 33_333):
        for unit in (33_333, 40_001, 12_345):
            lines = [
                product(unit=unit),
                PricingLine(
                    key="svc:x",
                    listing_id=SERVICE,
                    vendor_id=VENDOR,
                    qty=1,
                    unit_price_ngwee=60_007,
                    item_kind="service",
                ),
            ]
            priced = price_cart(lines, [bundle(target)])
            if not priced.applications:
                continue
            assert priced.subtotal_ngwee == target
            assert all(o.final_total_ngwee >= 1 for o in priced.lines.values())


def test_percent_bundle_with_service_as_addon_discounts_only_the_service() -> None:
    lines = [product(), booked(0).pricing_line()]
    priced = price_cart(lines, [bundle(pct=25)])
    assert priced.lines["p1"].final_total_ngwee == 40_000
    assert priced.lines[f"svc:{BOOKING_ITEM}"].final_total_ngwee == 45_000  # 25% of 60_000 off


def test_service_as_anchor_in_percent_mode_gets_no_discount() -> None:
    offer = bundle(
        pct=50,
        items=(
            OfferItemDef("anchor", "service", SERVICE),
            OfferItemDef("addon", "product", PRODUCT),
        ),
    )
    priced = price_cart([product(), booked(0).pricing_line()], [offer])
    assert priced.lines[f"svc:{BOOKING_ITEM}"].final_total_ngwee == 60_000
    assert priced.lines["p1"].final_total_ngwee == 20_000


def test_event_ticket_plus_service_bundle() -> None:
    offer = bundle(
        70_000,
        items=(OfferItemDef("anchor", "event", EVENT), OfferItemDef("addon", "service", SERVICE)),
    )
    ticket = PricingLine(
        key="ticket:t1",
        listing_id=EVENT,
        vendor_id=VENDOR,
        qty=2,
        unit_price_ngwee=20_000,
        item_kind="event",
    )
    priced = price_cart([ticket, booked(0).pricing_line()], [offer])
    # One set = 1 ticket (20_000) + service (60_000); 80_000 -> 70_000.
    assert priced.subtotal_ngwee == 70_000 + 20_000  # second ticket stays at list
    assert priced.lines["ticket:t1"].offer_id == OFFER


def test_discount_over_the_cap_is_skipped() -> None:
    priced = price_cart([product(), booked(0).pricing_line()], [bundle(5_000)], max_discount_pct=50)
    assert priced.applications == ()
    assert priced.subtotal_ngwee == 100_000


def test_missing_member_means_no_bundle_price() -> None:
    priced = price_cart([booked(0).pricing_line()], [bundle()])
    assert priced.applications == ()


# ---------------------------------------------------------------------------
# Cart / placement: an open booking stands in for the service line
# ---------------------------------------------------------------------------


def test_open_booking_discounts_the_other_members_and_is_stripped() -> None:
    # Booked at 48_000 of 60_000; product 40_000 -> 32_000 (bundle 80_000).
    pending = [booked(48_000)]
    priced = sb.price_with_service_lines(
        [product()], [bundle(80_000)], pending, max_discount_pct=90
    )
    assert set(priced.lines) == {"p1"}  # the stand-in service line is not a cart line
    assert priced.lines["p1"].final_total_ngwee == 32_000
    assert priced.savings_ngwee == 8_000  # the service's 12_000 was taken at booking time
    application = priced.applications[0]
    assert application.line_keys == ("p1",)
    assert application.discount_ngwee == 8_000
    assert application.snapshot["service_order_item_id"] == BOOKING_ITEM


def test_booked_total_plus_cart_total_is_the_bundle_price() -> None:
    pending = [booked(48_000)]
    priced = sb.price_with_service_lines(
        [product()], [bundle(80_000)], pending, max_discount_pct=90
    )
    assert pending[0].final_total_ngwee + priced.subtotal_ngwee == 80_000


def test_price_drift_since_booking_drops_the_offer_instead_of_mispricing() -> None:
    # The vendor raised the product price after the booking: the engine would now give the
    # service a different share than the one frozen on the booking -> products pay list.
    priced = sb.price_with_service_lines(
        [product(unit=50_000)], [bundle(80_000)], [booked(48_000)], max_discount_pct=90
    )
    assert priced.applications == ()
    assert priced.lines["p1"].final_total_ngwee == 50_000


def test_no_open_booking_means_list_price() -> None:
    priced = sb.price_with_service_lines([product()], [bundle(80_000)], [], max_discount_pct=90)
    assert priced.applications == ()
    assert priced.subtotal_ngwee == 40_000


def test_booking_of_another_offer_does_not_discount() -> None:
    other = sb.PendingServiceLine(
        order_item_id=BOOKING_ITEM,
        offer_id="0ffe0000-0000-4000-8000-0000000000ff",
        service_id="5e000000-0000-4000-8000-0000000000ff",
        vendor_id=VENDOR,
        list_total_ngwee=60_000,
        final_total_ngwee=48_000,
    )
    priced = sb.price_with_service_lines(
        [product()], [bundle(80_000)], [other], max_discount_pct=90
    )
    assert priced.applications == ()


def test_product_order_lines_carry_the_booking_link() -> None:
    priced = sb.price_with_service_lines(
        [product()], [bundle(80_000)], [booked(48_000)], max_discount_pct=90
    )
    cart_line = CartLineInput(
        cart_item_id="p1",
        listing_id=PRODUCT,
        vendor_id=VENDOR,
        qty=1,
        unit_price_ngwee=40_000,
        title_snapshot="Frame",
    )
    expanded = expand_priced_lines([cart_line], priced)
    assert sum(line.qty * line.unit_price_ngwee for line in expanded) == 32_000
    assert all(
        line.offer_snapshot and line.offer_snapshot["service_order_item_id"] == BOOKING_ITEM
        for line in expanded
    )


def test_expand_unified_for_order_uses_pending_bookings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        apply_mod, "load_offers_for_pricing", lambda *a, **k: ([bundle(80_000)], 90)
    )
    monkeypatch.setattr(apply_mod, "_pending_service_lines", lambda *a, **k: [booked(48_000)])
    cart_line = CartLineInput(
        cart_item_id="p1",
        listing_id=PRODUCT,
        vendor_id=VENDOR,
        qty=1,
        unit_price_ngwee=40_000,
        title_snapshot="Frame",
    )
    lines, _tickets, priced = apply_mod.expand_unified_for_order(
        [cart_line], [], MagicMock(), customer_id=CUSTOMER
    )
    assert priced is not None
    assert sum(line.qty * line.unit_price_ngwee for line in lines) == 32_000
    assert lines[0].offer_id == OFFER


def test_pending_lookup_failure_fails_closed_to_list_price(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("db down")

    monkeypatch.setattr(apply_mod, "load_pending_service_lines", boom)
    assert apply_mod._pending_service_lines(MagicMock(), CUSTOMER, [bundle()]) == []
    assert apply_mod._pending_service_lines(MagicMock(), None, [bundle()]) == []


# ---------------------------------------------------------------------------
# Which booking rows count as open
# ---------------------------------------------------------------------------


def row(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": BOOKING_ITEM,
        "offer_id": OFFER,
        "item_kind": "service_deposit",
        "offer_snapshot": {
            "kind": "service",
            "service_id": SERVICE,
            "line_list_total_ngwee": 60_000,
            "line_final_total_ngwee": 48_000,
        },
        "orders": {
            "id": "o1",
            "vendor_id": VENDOR,
            "status": "placed",
            "created_at": (NOW - timedelta(hours=1)).isoformat(),
            "checkout_groups": {"status": "completed"},
        },
    }
    base.update(over)
    return base


def open_rows(*rows: dict[str, Any], require_paid: bool = True) -> list[sb.PendingServiceLine]:
    return sb.pending_service_lines_from_rows(list(rows), require_paid=require_paid)


def test_fresh_open_booking_counts() -> None:
    (line,) = open_rows(row())
    assert (line.list_total_ngwee, line.final_total_ngwee, line.vendor_id) == (
        60_000,
        48_000,
        VENDOR,
    )


def test_cancelled_expired_unpaid_or_malformed_bookings_do_not_count() -> None:
    cancelled = row()
    cancelled["orders"] = {**cancelled["orders"], "status": "cancelled"}
    expired = row()
    expired["orders"] = {**expired["orders"], "checkout_groups": {"status": "expired"}}
    abandoned = row()
    abandoned["orders"] = {**abandoned["orders"], "checkout_groups": {"status": "abandoned"}}
    unpaid = row()
    unpaid["orders"] = {**unpaid["orders"], "checkout_groups": {"status": "pending"}}
    bad_snapshot = row(offer_snapshot={"kind": "service", "service_id": SERVICE})
    not_service = row(item_kind="product")
    assert open_rows(cancelled, expired, abandoned, unpaid, bad_snapshot, not_service) == []


def test_unpaid_booking_never_stands_in_but_still_blocks_a_second_booking() -> None:
    unpaid = row()
    unpaid["orders"] = {**unpaid["orders"], "checkout_groups": {"status": "pending"}}
    assert open_rows(unpaid) == []
    assert len(open_rows(unpaid, require_paid=False)) == 1


def test_an_old_paid_unconsumed_booking_stays_open_so_it_cannot_be_repeated() -> None:
    old = row()
    old["orders"] = {**old["orders"], "created_at": (NOW - timedelta(days=30)).isoformat()}
    assert len(open_rows(old)) == 1


def test_a_booking_already_used_by_an_open_order_does_not_count_again() -> None:
    used = {
        "id": "p-item",
        "offer_id": OFFER,
        "item_kind": "product",
        "offer_snapshot": {"service_order_item_id": BOOKING_ITEM},
        "orders": {"status": "placed", "checkout_groups": {"status": "pending"}},
    }
    assert open_rows(row(), used) == []
    # ... but once that order is cancelled the booking is open again.
    freed = {**used, "orders": {"status": "cancelled", "checkout_groups": None}}
    assert len(open_rows(row(), freed)) == 1


# ---------------------------------------------------------------------------
# Booking price: price_service_booking
# ---------------------------------------------------------------------------


@pytest.fixture
def booking_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    env: dict[str, Any] = {
        "enabled": True,
        "offers": [bundle(80_000)],
        "basket": [product()],
        "rows": [],
        "limits": {},
        "used": {},
    }
    monkeypatch.setattr(sb, "offers_enabled", lambda _c: env["enabled"])
    monkeypatch.setattr(sb, "load_live_offer_rows", lambda *_a, **_k: env["offers"])
    monkeypatch.setattr(sb, "_cart_basket", lambda *_a, **_k: env["basket"])
    monkeypatch.setattr(sb, "_customer_offer_item_rows", lambda *_a, **_k: env["rows"])
    monkeypatch.setattr(sb, "per_customer_limits", lambda *_a, **_k: env["limits"])
    monkeypatch.setattr(sb, "customer_offer_use_counts", lambda *_a, **_k: env["used"])
    monkeypatch.setattr(sb, "max_discount_pct", lambda _c: 90)
    return env


def price(**over: Any) -> sb.ServiceBookingPrice:
    kwargs: dict[str, Any] = {
        "customer_id": CUSTOMER,
        "service_id": SERVICE,
        "vendor_id": VENDOR,
        "booking_price_ngwee": 60_000,
        "offer_id": OFFER,
    }
    kwargs.update(over)
    return sb.price_service_booking(MagicMock(), **kwargs)


def test_booking_is_priced_at_the_pro_rata_share(booking_env: dict[str, Any]) -> None:
    result = price()
    assert (result.list_total_ngwee, result.final_total_ngwee) == (60_000, 48_000)
    assert result.discount_ngwee == 12_000
    assert result.snapshot["kind"] == "service"
    assert result.snapshot["service_id"] == SERVICE
    assert result.snapshot["line_final_total_ngwee"] == 48_000
    assert result.snapshot["offer_id"] == OFFER


def test_booking_share_matches_what_the_cart_later_prices(booking_env: dict[str, Any]) -> None:
    booked_price = price()
    pending = [booked(booked_price.final_total_ngwee)]
    cart = sb.price_with_service_lines([product()], [bundle(80_000)], pending, max_discount_pct=90)
    assert booked_price.final_total_ngwee + cart.subtotal_ngwee == 80_000


def test_bundle_incomplete_names_the_missing_items(booking_env: dict[str, Any]) -> None:
    booking_env["basket"] = []
    with pytest.raises(AppError) as exc:
        price()
    assert exc.value.code == "offers.bundle_incomplete"
    assert exc.value.http_status == 409
    assert exc.value.details["missing_ref_ids"] == [PRODUCT]


def test_other_vendors_cart_lines_do_not_complete_the_bundle(booking_env: dict[str, Any]) -> None:
    booking_env["basket"] = [
        PricingLine(
            key="x", listing_id=PRODUCT, vendor_id=OTHER_VENDOR, qty=1, unit_price_ngwee=40_000
        )
    ]
    with pytest.raises(AppError) as exc:
        price()
    assert exc.value.code == "offers.bundle_incomplete"


def test_flag_off_refuses(booking_env: dict[str, Any]) -> None:
    booking_env["enabled"] = False
    with pytest.raises(AppError) as exc:
        price()
    assert exc.value.code == "offers.disabled"


@pytest.mark.parametrize(
    "offers",
    [
        [],  # not live / not found
        [
            bundle(80_000).__class__(  # a different vendor's offer
                id=OFFER,
                vendor_id=OTHER_VENDOR,
                offer_type="bundle",
                title="x",
                items=bundle().items,
                bundle_pricing="fixed_price",
                bundle_price_ngwee=80_000,
            )
        ],
        [
            bundle(
                items=(
                    OfferItemDef("anchor", "product", PRODUCT),
                    OfferItemDef("addon", "service", "5e000000-0000-4000-8000-0000000000ff"),
                ),
            )
        ],  # does not contain this service
    ],
)
def test_offer_that_does_not_cover_this_service_is_refused(
    booking_env: dict[str, Any], offers: list[OfferDef]
) -> None:
    booking_env["offers"] = offers
    with pytest.raises(AppError) as exc:
        price()
    assert exc.value.code == "offers.not_available"


def test_per_customer_limit_is_enforced(booking_env: dict[str, Any]) -> None:
    booking_env["limits"] = {OFFER: 1}
    booking_env["used"] = {OFFER: 1}
    with pytest.raises(AppError) as exc:
        price()
    assert exc.value.code == "offers.limit_reached"
    booking_env["used"] = {OFFER: 0}
    assert price().final_total_ngwee == 48_000


def test_second_open_booking_is_refused_even_if_old_or_unpaid(booking_env: dict[str, Any]) -> None:
    for status, age in (("completed", timedelta(days=30)), ("pending", timedelta(minutes=5))):
        existing = row()
        existing["orders"] = {
            **existing["orders"],
            "created_at": (NOW - age).isoformat(),
            "checkout_groups": {"status": status},
        }
        booking_env["rows"] = [existing]
        with pytest.raises(AppError) as exc:
            price()
        assert exc.value.code == "offers.service_booking_pending"


def test_discount_beyond_the_admin_cap_is_not_applied_to_a_booking(
    booking_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sb, "max_discount_pct", lambda _c: 10)
    with pytest.raises(AppError) as exc:
        price()
    assert exc.value.code == "offers.bundle_incomplete"


# ---------------------------------------------------------------------------
# returns_guard: service lines of a bundle are not goods returns
# ---------------------------------------------------------------------------


def guard_client(row: dict[str, Any]) -> MagicMock:
    client = MagicMock()
    client.client.table.return_value.select.return_value.eq.return_value.execute.return_value = (
        MagicMock(data=[row])
    )
    return client


@pytest.mark.parametrize("kind", ["service_deposit", "service_balance"])
def test_offer_priced_service_line_cannot_enter_the_goods_return_lanes(kind: str) -> None:
    client = guard_client({"id": "i", "item_kind": kind, "offer_id": OFFER, "is_offer_gift": False})
    with pytest.raises(AppError) as exc:
        assert_not_offer_gift(client, "i")
    assert exc.value.code == "returns.offer_service_not_returnable"
    assert exc.value.http_status == 409


def test_plain_service_line_and_normal_product_line_pass_the_guard() -> None:
    assert_not_offer_gift(
        guard_client({"id": "i", "item_kind": "service_deposit", "offer_id": None}), "i"
    )
    assert_not_offer_gift(
        guard_client(
            {"id": "i", "item_kind": "product", "offer_id": OFFER, "is_offer_gift": False}
        ),
        "i",
    )


def test_free_gift_is_still_refused() -> None:
    client = guard_client(
        {"id": "i", "item_kind": "product", "offer_id": OFFER, "is_offer_gift": True}
    )
    with pytest.raises(AppError) as exc:
        assert_not_offer_gift(client, "i")
    assert exc.value.code == "returns.offer_gift_not_returnable"


# ---------------------------------------------------------------------------
# A consumed booking cannot be refunded while the set order stands
# ---------------------------------------------------------------------------


def refund_client(users: list[dict[str, Any]]) -> MagicMock:
    client = MagicMock()
    table = client.client.table.return_value
    table.select.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{"id": BOOKING_ITEM, "item_kind": "service_deposit", "offer_id": OFFER}]
    )
    table.select.return_value.eq.return_value.neq.return_value.execute.return_value = MagicMock(
        data=users
    )
    return client


def test_refund_of_a_consumed_service_booking_is_refused() -> None:
    from app.services.offers.returns_guard import assert_service_booking_not_consumed

    users = [
        {"id": "u", "orders": {"status": "placed", "checkout_groups": {"status": "completed"}}}
    ]
    with pytest.raises(AppError) as exc:
        assert_service_booking_not_consumed(refund_client(users), "order-1")
    assert exc.value.code == "offers.service_booking_in_use"


def test_refund_allowed_when_the_set_was_cancelled_or_never_placed() -> None:
    from app.services.offers.returns_guard import assert_service_booking_not_consumed

    assert_service_booking_not_consumed(refund_client([]), "order-1")
    expired = [
        {"id": "u", "orders": {"status": "placed", "checkout_groups": {"status": "expired"}}}
    ]
    assert_service_booking_not_consumed(refund_client(expired), "order-1")


def test_dispute_or_admin_refund_of_a_consumed_booking_is_allowed_and_logged() -> None:
    from app.services.offers.returns_guard import assert_service_booking_not_consumed

    users = [
        {
            "id": "u",
            "order_id": "set-order",
            "orders": {"status": "delivered", "checkout_groups": {"status": "completed"}},
        }
    ]
    client = refund_client(users)
    assert_service_booking_not_consumed(
        client, "order-1", allow_override=True, actor="admin-1", reason="dispute"
    )
    inserted = client.client.table.return_value.insert.call_args.args[0]
    assert inserted["action"] == "offers.service_booking_override"
    assert inserted["entity_id"] == "order-1"
    assert inserted["after"]["set_order_id"] == "set-order"
    assert inserted["after"]["set_discount_borne_by"] == "vendor"


def test_override_fails_the_refund_when_the_audit_write_fails() -> None:
    from app.services.offers.returns_guard import assert_service_booking_not_consumed

    users = [
        {"id": "u", "orders": {"status": "placed", "checkout_groups": {"status": "completed"}}}
    ]
    client = refund_client(users)
    client.client.table.return_value.insert.return_value.execute.side_effect = RuntimeError("x")
    with pytest.raises(AppError) as exc:
        assert_service_booking_not_consumed(client, "order-1", allow_override=True, actor="a")
    assert exc.value.code == "offers.service_booking_override_audit_failed"


def test_override_actor_is_recorded() -> None:
    from app.services.offers.returns_guard import assert_service_booking_not_consumed

    users = [
        {"id": "u", "orders": {"status": "placed", "checkout_groups": {"status": "completed"}}}
    ]
    client = refund_client(users)
    assert_service_booking_not_consumed(client, "order-1", allow_override=True, actor="admin-9")
    assert client.client.table.return_value.insert.call_args.args[0]["actor"] == "admin-9"


def test_unpaid_cancel_job_skips_a_consumed_booking_instead_of_looping(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from app.routers import internal_order_jobs as jobs

    def boom(**_: Any) -> None:
        raise AppError(code="offers.service_booking_in_use", message="x", http_status=409)

    monkeypatch.setattr(jobs, "transition_order", boom)
    assert jobs._process_unpaid_cancel(["o1", "o2"], 24) == (0, 2)


def test_self_service_refund_stays_blocked_without_the_override() -> None:
    from app.services.offers.returns_guard import assert_service_booking_not_consumed

    users = [
        {"id": "u", "orders": {"status": "delivered", "checkout_groups": {"status": "completed"}}}
    ]
    with pytest.raises(AppError) as exc:
        assert_service_booking_not_consumed(refund_client(users), "order-1")
    assert exc.value.code == "offers.service_booking_in_use"
