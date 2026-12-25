"""Disposable-Postgres tests for ``vendor_order_push_enqueue`` (20261226180000).

Uses the same database fixture as the in-app notification tests
(``IN_APP_NOTIF_TEST_DATABASE_URL``); skipped without it. Every case runs in a
rolled-back transaction.
"""

from __future__ import annotations

from tests.rls.conftest import PgConn
from tests.test_in_app_notifications_db import (
    CUSTOMER_A,
    ORDER_PENDING,
    VENDOR_A,
    VENDOR_A_OWNER,
    _as,
    _tx,
)
from tests.test_in_app_notifications_db import db as in_app_db

db = in_app_db  # re-export the module-scoped disposable-DB fixture


def _setup(*, age: str = "1 minute", cod: str = "true", seen: str = "1 day") -> str:
    """One waiting order for vendor A, one phone registered by its owner."""
    return f"""
    UPDATE public.orders SET status = 'cancelled' WHERE status = 'placed'
      AND id <> '{ORDER_PENDING}';
    UPDATE public.orders
    SET status = 'placed', vendor_id = '{VENDOR_A}', cod = {cod},
        created_at = now() - interval '{age}'
    WHERE id = '{ORDER_PENDING}';
    INSERT INTO public.device_tokens (user_id, vendor_id, token, platform, last_seen_at)
    VALUES ('{VENDOR_A_OWNER}', '{VENDOR_A}', 'ExponentPushToken[db-test-device]', 'android',
            now() - interval '{seen}');
    """


_RUN = "SET LOCAL ROLE service_role; SELECT public.vendor_order_push_enqueue(); RESET ROLE;"
_KINDS = "SELECT 'kind:' || kind FROM public.vendor_push_deliveries ORDER BY kind;"


def _kinds(db: PgConn, setup: str) -> list[str]:
    rows = _tx(db, setup + _RUN + _RUN + _KINDS)  # twice: once-only
    return [r.removeprefix("kind:") for r in rows if r.startswith("kind:")]


def test_flag_is_inserted_off(db: PgConn) -> None:
    rows = _tx(
        db, "SELECT enabled::text FROM public.feature_flags WHERE flag = 'vendor_order_push';"
    )
    assert rows == ["false"]


def test_new_cash_order_queues_one_alert(db: PgConn) -> None:
    assert _kinds(db, _setup()) == ["new_order"]


def test_reminder_is_due_from_half_the_window_until_it_ends(db: PgConn) -> None:
    assert _kinds(db, _setup(age="11 hours")) == []
    assert _kinds(db, _setup(age="13 hours")) == ["accept_reminder"]
    assert _kinds(db, _setup(age="25 hours")) == []


def test_unpaid_prepaid_order_does_not_alert(db: PgConn) -> None:
    unpaid = (
        _setup(cod="false")
        + """
    DELETE FROM public.payments;
    """
    )
    assert _kinds(db, unpaid) == []


def test_accepted_order_and_abandoned_phone_do_not_alert(db: PgConn) -> None:
    accepted = _setup() + (
        f"UPDATE public.orders SET status = 'confirmed' WHERE id = '{ORDER_PENDING}';"
    )
    assert _kinds(db, accepted) == []
    assert _kinds(db, _setup(seen="15 days")) == []


def test_queue_and_function_are_closed_to_clients(db: PgConn) -> None:
    for sql in (
        "SELECT count(*) FROM public.vendor_push_deliveries;",
        "SELECT public.vendor_order_push_enqueue();",
    ):
        ok, rows, error = _as(db, CUSTOMER_A, sql)
        assert not ok and "permission denied" in (error or "").lower(), (rows, error)
