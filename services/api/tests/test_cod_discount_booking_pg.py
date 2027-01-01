"""A discounted cash order is booked for exactly what the buyer pays (Codex, #1624).

Two kinds of discount exist. An offer (bundle) discount lowers the unit price of the order
lines, so items + delivery is the buyer's total: placed here through the real checkout,
handed in, booked and replayed. A coupon or a platform fee changes the total outside the
lines: checkout and the database refuse it on a cash order, and the booking refuses it too.
Real Postgres; skipped when none is reachable.
"""

# ruff: noqa: F811
from __future__ import annotations

import uuid
from dataclasses import replace

import pytest
from app.errors import AppError
from app.services.offers.apply import expand_cart_lines_for_order
from app.services.orders.create import (
    CartLineInput,
    CouponOrderPlan,
    VendorFulfilmentInput,
    create_orders_atomic,
)
from app.services.payments import cod
from app.services.payments.cod import confirm_cod_collection
from app.services.stock.claim import claim_reservation
from app.supabase_client import SupabaseServiceClient
from tests.cod_custody import deliver_by_rider
from tests.rls.conftest import PgConn
from tests.test_cod import ADMIN_ID, seed_ledger_accounts
from tests.test_offers_order_db import (  # noqa: F401  (fixtures and helpers)
    CUSTOMER_ID,
    VENDOR_A,
    _listing,
    _offer,
    _order_id,
    _place,
    _scalar,
    db,
    db_url_env,
    service,
)
from tests.test_order_creation import _insert_checkout_group

ANCHOR, ADDON, DELIVERY_FEE = 10_000, 4_000, 3_000
#: 10 000 + 2 x 4 000, one add-on at 75% off (3 000).
PAID_ITEMS = 15_000


@pytest.fixture(autouse=True)
def _ready(db: PgConn, db_url_env: None) -> None:
    seed_ledger_accounts(db)
    # One open cash order per buyer: close what an earlier test left open.
    assert db.run(
        "UPDATE public.orders SET status = 'cancelled' "
        f"WHERE customer_id = '{CUSTOMER_ID}' AND cod AND status = 'placed';"
    ).ok


def _discounted_order(db: PgConn, service: SupabaseServiceClient, *, delivery: bool) -> str:
    anchor, addon = _listing(db, price=ANCHOR), _listing(db, price=ADDON)
    _offer(
        db,
        offer_type="bundle",
        items=[("anchor", anchor), ("addon", addon)],
        extra={"bundle_pricing": "addon_percent_off", "addon_percent_off": 75},
    )
    session_id, _ = _place(db, service, [(anchor, 1, ANCHOR), (addon, 2, ADDON)])
    order_id = _order_id(db, session_id)
    fee = DELIVERY_FEE if delivery else 0
    done = db.run(
        f"""BEGIN;
UPDATE public.checkout_groups SET delivery_fee_ngwee = {fee}, total_ngwee = subtotal_ngwee + {fee}
WHERE id = '{session_id}';
UPDATE public.orders SET status = 'delivered', delivery_fee_ngwee = {fee},
  fulfilment = '{"delivery" if delivery else "pickup"}'
WHERE id = '{order_id}';
COMMIT;"""
    )
    assert done.ok, done.error
    return order_id


def _buyer_total(db: PgConn, order_id: str) -> int:
    """The total of the checkout: what the buyer was shown and hands over."""
    return int(
        _scalar(
            db,
            "SELECT g.total_ngwee::text FROM public.checkout_groups g "
            f"JOIN public.orders o ON o.checkout_group_id = g.id WHERE o.id = '{order_id}';",
        )
    )


def _balances(db: PgConn, order_id: str) -> dict[str, int]:
    result = db.run(
        "SELECT a.kind || '|' || sum(p.amount_ngwee) FROM public.ledger_postings p "
        "JOIN public.ledger_transactions t ON t.id = p.transaction_id "
        "JOIN public.ledger_accounts a ON a.id = p.account_id "
        f"WHERE t.order_id = '{order_id}' GROUP BY a.kind;"
    )
    assert result.ok, result.error
    return {kind: int(amount) for kind, amount in (row.split("|") for row in result.rows)}


def _transactions(db: PgConn, order_id: str) -> int:
    return int(
        _scalar(
            db,
            f"SELECT count(*)::text FROM public.ledger_transactions WHERE order_id = '{order_id}';",
        )
    )


def _commission(db: PgConn, order_id: str) -> int:
    return int(
        _scalar(
            db,
            "SELECT sum((l ->> 'line_total_ngwee')::bigint * (l ->> 'rate_bps')::bigint / 10000)"
            "::text FROM public.orders o, jsonb_array_elements(o.commission_snapshot -> 'lines') l "
            f"WHERE o.id = '{order_id}';",
        )
    )


def _confirm(order_id: str) -> cod.CodCollectionResult:
    return confirm_cod_collection(order_id=order_id, actor_id=ADMIN_ID, note="test")


def test_a_discounted_order_is_booked_for_the_buyer_total_once(
    db: PgConn, service: SupabaseServiceClient
) -> None:
    order_id = _discounted_order(db, service, delivery=True)
    total = _buyer_total(db, order_id)
    assert total == PAID_ITEMS + DELIVERY_FEE
    deliver_by_rider(db, order_id, total)

    first = _confirm(order_id)
    assert first.collectable_ngwee == total

    commission = _commission(db, order_id)
    assert 0 < commission < PAID_ITEMS
    booked = _balances(db, order_id)
    assert booked["platform_cash"] == total
    assert booked["vendor_payable"] == -(PAID_ITEMS - commission)
    assert booked["commission_revenue"] == -commission
    assert booked["escrow"] == 0
    assert sum(booked.values()) == 0
    count = _transactions(db, order_id)

    second = _confirm(order_id)
    assert second.collectable_ngwee == total
    assert _balances(db, order_id) == booked
    assert _transactions(db, order_id) == count


def test_a_hand_in_of_the_undiscounted_price_is_refused(
    db: PgConn, service: SupabaseServiceClient
) -> None:
    order_id = _discounted_order(db, service, delivery=True)
    deliver_by_rider(db, order_id, ANCHOR + 2 * ADDON + DELIVERY_FEE)
    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    assert exc.value.code == "cod_remittance_required"
    assert (exc.value.details or {})["reason"] == "remittance_amount_differs"
    assert _transactions(db, order_id) == 0


def test_a_shop_that_took_the_discounted_cash_owes_only_the_commission(
    db: PgConn, service: SupabaseServiceClient
) -> None:
    order_id = _discounted_order(db, service, delivery=False)
    assert _buyer_total(db, order_id) == PAID_ITEMS
    _confirm(order_id)
    booked = _balances(db, order_id)
    assert "platform_cash" not in booked
    assert booked["vendor_payable"] == _commission(db, order_id)
    assert booked["escrow"] == 0


# --- discounts outside the order lines never reach a cash order -------------------------


def test_checkout_refuses_a_coupon_on_a_cash_order(
    db: PgConn, service: SupabaseServiceClient
) -> None:
    listing = _listing(db, price=ANCHOR)
    lines, _ = expand_cart_lines_for_order(
        [
            CartLineInput(
                cart_item_id=str(uuid.uuid4()),
                listing_id=listing,
                vendor_id=VENDOR_A,
                qty=1,
                unit_price_ngwee=ANCHOR,
                title_snapshot="Item",
            )
        ],
        service.client,
        customer_id=CUSTOMER_ID,
    )
    session_id = str(uuid.uuid4())
    _insert_checkout_group(
        db,
        session_id=session_id,
        idempotency_key=f"chk-{session_id}",
        subtotal=ANCHOR,
        delivery_fee=0,
        total=ANCHOR,
    )
    assert db.run(
        "UPDATE public.checkout_groups SET discount_ngwee = 2000, total_ngwee = 8000 "
        f"WHERE id = '{session_id}';"
    ).ok
    assert claim_reservation(
        listing_id=listing, checkout_group_id=session_id, qty=1, ttl_minutes=15
    ).claimed

    with pytest.raises(AppError) as exc:
        create_orders_atomic(
            client=service.client,
            customer_id=CUSTOMER_ID,
            session_id=session_id,
            idempotency_key=f"idem-{session_id}",
            payment_method="cod",
            cart_lines=lines,
            vendor_groups=[
                VendorFulfilmentInput(
                    vendor_id=VENDOR_A,
                    fulfilment="pickup",
                    delivery_zone=None,
                    delivery_fee_ngwee=0,
                    subtotal_ngwee=ANCHOR,
                )
            ],
            coupon=CouponOrderPlan(
                coupon_id=str(uuid.uuid4()),
                funder="platform",
                discount_ngwee=2_000,
                line_discounts={listing: 2_000},
            ),
        )
    assert exc.value.code == "coupon.cod_not_allowed"
    assert (
        _scalar(
            db,
            f"SELECT count(*)::text FROM public.orders WHERE checkout_group_id = '{session_id}';",
        )
        == "0"
    )


def test_the_database_refuses_a_coupon_on_a_cash_order(
    db: PgConn, service: SupabaseServiceClient
) -> None:
    order_id = _discounted_order(db, service, delivery=False)
    refused = db.run(
        "UPDATE public.orders SET coupon_discount_ngwee = 1000, coupon_funder = 'platform' "
        f"WHERE id = '{order_id}';"
    )
    assert not refused.ok
    assert "orders_coupon_consistency_check" in (refused.error or "")


@pytest.mark.parametrize("column", ["coupon_discount_ngwee", "platform_fee_ngwee"])
def test_the_booking_refuses_a_total_it_cannot_book(
    db: PgConn,
    service: SupabaseServiceClient,
    column: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Behind the checks above: were such an order to exist, nothing would be booked."""
    order_id = _discounted_order(db, service, delivery=True)
    deliver_by_rider(db, order_id, _buyer_total(db, order_id))
    if column == "platform_fee_ngwee":
        assert db.run(
            f"UPDATE public.orders SET platform_fee_ngwee = 500 WHERE id = '{order_id}';"
        ).ok
    else:
        # The database refuses to store one, so only the loaded order can carry it.
        real = cod._load_cod_order
        monkeypatch.setattr(
            cod, "_load_cod_order", lambda oid: replace(real(oid), coupon_discount_ngwee=500)
        )
    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    assert (exc.value.code, exc.value.http_status) == ("cod_total_mismatch", 409)
    assert _transactions(db, order_id) == 0
