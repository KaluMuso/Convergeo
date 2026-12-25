"""Cash on delivery orders count as paid once the cash is recorded, on a live database.

One day holds a prepaid order, a cash order whose cash was collected, a cash order still
on its way, and a cash checkout that was cancelled after the cash came in. Every report
must agree on them, and cash must never look like a payment that does not reconcile.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta

import pytest
from app.services.analytics import dashboards, performance
from app.services.analytics.metrics import commercial_daily, commercial_summary
from app.services.db import reset_pools
from tests.rls.conftest import PgConn
from tests.rls.test_analytics_performance_db import (
    DAY,
    L1,
    L2,
    L3,
    P1,
    P2,
    P3,
    SERVICE,
    V1,
    V2,
    WINDOW,
    A,
    B,
    _catalog,
    _cleanup,
    _group,
    _order,
    _payment,
    ts,
    u,
)

AT = ts(DAY, "10:00:00")
PREPAID, COLLECTED, ON_ITS_WAY, CANCELLED = 0x01, 0x02, 0x03, 0x04


def _collect(txn: int, order: int, kind: str = "cod_collected") -> str:
    return (
        "INSERT INTO public.ledger_transactions (id, kind, idempotency_key, order_id) VALUES "
        f"('{u(txn)}', '{kind}', 'cod-collect-{u(order)}', '{u(order)}')"
    )


def _seed(db: PgConn, kind: str) -> None:
    statements = [
        *_catalog(),
        _group(0x61, A, AT),
        *_order(PREPAID, 0x61, A, V1, L1, qty=1, price=10_000, fee=2_000, rate_bps=1000, at=AT),
        _payment(0x61, "success", AT),
        _group(0x62, B, AT),
        *_order(COLLECTED, 0x62, B, V2, L2, qty=2, price=3_000, fee=1_000, rate_bps=1000, at=AT),
        _collect(0x72, COLLECTED, kind),
        _group(0x63, B, AT),
        *_order(ON_ITS_WAY, 0x63, B, V1, L3, qty=1, price=5_000, fee=0, rate_bps=1000, at=AT),
        _group(0x64, A, AT),
        *_order(
            CANCELLED,
            0x64,
            A,
            V1,
            L3,
            qty=1,
            price=4_000,
            fee=0,
            rate_bps=1000,
            at=AT,
            status="cancelled",
        ),
        _collect(0x74, CANCELLED, kind),
        "UPDATE public.orders SET cod = true WHERE id IN "
        f"('{u(COLLECTED)}', '{u(ON_ITS_WAY)}', '{u(CANCELLED)}')",
        # The checkout total is what the successful payment is checked against.
        f"UPDATE public.checkout_groups SET subtotal_ngwee = 100, total_ngwee = 100 "
        f"WHERE id = '{u(0x61)}'",
    ]
    result = db.run_script("BEGIN;\n" + SERVICE + ";\n".join(statements) + ";\nCOMMIT;\n")
    assert result.ok, result.error


@pytest.fixture
def live(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> Generator[PgConn, None, None]:
    monkeypatch.setenv("SUPABASE_DB_URL", db.dsn)
    _cleanup(db)
    yield db
    _cleanup(db)
    reset_pools()


@pytest.mark.parametrize(
    "kind", ["cod_collected", "cod_collected_by_vendor", "door_payment_collected"]
)
def test_collected_cash_is_a_paid_order_in_every_report(live: PgConn, kind: str) -> None:
    _seed(live, kind)

    (day,) = commercial_daily(DAY, DAY)
    assert day.orders_placed == 4
    assert day.orders_paid == 3  # prepaid, collected, and collected then cancelled
    assert (day.paid_checkouts, day.cash_checkouts) == (3, 2)
    assert day.gmv_paid_ngwee == 12_000 + 7_000
    # Only the online payment is reconciled against a checkout.
    assert day.payments_succeeded == 1
    assert not day.payment_mismatch
    summary = commercial_summary(DAY, DAY)
    assert summary.reconciled is True
    assert summary.aov_ngwee == 6_333  # 19,000 / 3

    assert dashboards.paid_then_cancelled(DAY, DAY) == 1

    products = performance.scorecard("products", WINDOW, finance=True)
    orders = {item["id"]: item["orders"] for item in products["top"]}
    assert orders == {u(P1): 1, u(P2): 1}
    assert u(P3) not in orders  # cash not in yet, and the cancelled order

    funnel = performance.funnel_totals(WINDOW)
    assert (funnel["orders"], funnel["customers"]) == (2, 2)

    money = performance.contribution(WINDOW)
    assert money["orders"] == 2
    assert money["commission_ngwee"] == 1_000 + 600
    # Cash has no payment fee to book; a mobile money payment at the door does.
    assert money["fee_unbooked_orders"] == (2 if kind == "door_payment_collected" else 1)


def test_two_shops_in_one_cash_checkout_and_a_late_evening_order(live: PgConn) -> None:
    """Each shop's cash counts when it comes in; the checkout is counted once. 22:30 UTC the
    evening before is 00:30 in Lusaka on the day itself."""
    at = ts(DAY - timedelta(days=1), "22:30:00")
    statements = [
        *_catalog(),
        _group(0x62, B, at),
        *_order(0x02, 0x62, B, V1, L1, qty=1, price=3_000, fee=0, rate_bps=1000, at=at),
        *_order(0x03, 0x62, B, V2, L2, qty=1, price=4_000, fee=0, rate_bps=1000, at=at),
        _collect(0x72, 0x02),
    ]
    seeded = live.run_script("BEGIN;\n" + SERVICE + ";\n".join(statements) + ";\nCOMMIT;\n")
    assert seeded.ok, seeded.error
    (day,) = commercial_daily(DAY, DAY)
    assert (day.orders_paid, day.cash_checkouts, day.gmv_paid_ngwee) == (1, 1, 3_000)
    assert live.run(_collect(0x73, 0x03)).ok
    before, day = commercial_daily(DAY - timedelta(days=1), DAY)
    assert (before.orders_paid, before.gmv_paid_ngwee) == (0, 0)
    assert (day.orders_paid, day.cash_checkouts, day.gmv_paid_ngwee) == (2, 1, 7_000)
    assert not day.payment_mismatch


def test_an_order_paid_online_is_not_counted_again_as_cash(live: PgConn) -> None:
    _seed(live, "cod_collected")
    assert live.run(_collect(0x71, PREPAID)).ok
    (day,) = commercial_daily(DAY, DAY)
    assert (day.orders_paid, day.paid_checkouts, day.cash_checkouts) == (3, 3, 2)
    assert day.gmv_paid_ngwee == 19_000
    assert not day.payment_mismatch
