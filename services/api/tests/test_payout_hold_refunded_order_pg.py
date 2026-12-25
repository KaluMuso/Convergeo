"""Postgres-backed: which orders keep the 48 hour payout hold on a shop (#1226).

Skipped when no Postgres is reachable (same harness as test_manual_escrow_release_pg.py).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator

import pytest
from app.services.ledger import LedgerTemplate, post_transaction
from app.services.payouts.hold import (
    EscrowHoldNotElapsedError,
    assert_escrow_minimum_hold_elapsed,
)
from app.services.refunds.state import reverse_refund_ledger
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_release import (
    GROSS_NGEWEE,
    VENDOR_A,
    _insert_order,
    seed_escrow_for_order,
    seed_ledger_accounts,
)


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    seed_ledger_accounts(conn)
    yield conn


@pytest.fixture(autouse=True)
def _clean_shop(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(os.environ, "SUPABASE_DB_URL", db.dsn)
    # The hold looks at the whole shop, so orders left by an earlier test are aged.
    aged = db.run(
        "UPDATE public.ledger_transactions SET created_at = now() - interval '30 days' "
        f"WHERE order_id IN (SELECT id FROM public.orders WHERE vendor_id = '{VENDOR_A}');"
    )
    assert aged.ok, aged.error


def _paid_order(db: PgConn, *, status: str = "placed") -> str:
    order_id = str(uuid.uuid4())
    _insert_order(db, order_id=order_id, group_id=str(uuid.uuid4()), status=status)
    seed_escrow_for_order(db, suffix=order_id)
    return order_id


def _refund_row(db: PgConn, order_id: str, *, lane: int, amount: int) -> str:
    refund_id = str(uuid.uuid4())
    row = db.run(
        "INSERT INTO public.refunds (id, order_id, lane, amount_ngwee, source_key) "
        f"VALUES ('{refund_id}', '{order_id}', {lane}, {amount}, 'hold-{refund_id}');"
    )
    assert row.ok, row.error
    return refund_id


def _refund(db: PgConn, order_id: str, amount: int) -> str:
    refund_id = _refund_row(db, order_id, lane=1, amount=amount)
    post_transaction(
        idempotency_key=f"refund-{refund_id}-ledger",
        template=LedgerTemplate.REFUND_LANE1,
        order_id=order_id,
        refund_id=refund_id,
        refund_ngwee=amount,
    )
    return refund_id


def _held() -> bool:
    try:
        assert_escrow_minimum_hold_elapsed(VENDOR_A)
    except EscrowHoldNotElapsedError:
        return True
    return False


def test_fresh_paid_order_holds_the_shop(db: PgConn) -> None:
    _paid_order(db)
    assert _held()


def test_fully_refunded_order_does_not_hold_the_shop(db: PgConn) -> None:
    _refund(db, _paid_order(db, status="cancelled"), GROSS_NGEWEE)
    assert not _held()


def test_status_alone_does_not_lift_the_hold(db: PgConn) -> None:
    _paid_order(db, status="cancelled")
    assert _held()


def test_partly_refunded_order_still_holds_the_shop(db: PgConn) -> None:
    _refund(db, _paid_order(db), GROSS_NGEWEE - 1)
    assert _held()


def test_refunded_order_does_not_hide_another_fresh_order(db: PgConn) -> None:
    _paid_order(db)
    _refund(db, _paid_order(db), GROSS_NGEWEE)
    assert _held()


def test_refund_that_left_the_shop_a_share_still_holds(db: PgConn) -> None:
    """Escrow is empty, but the kept share is new shop money: 48 hours still apply."""
    order_id = _paid_order(db)
    refund_id = _refund_row(db, order_id, lane=2, amount=GROSS_NGEWEE - 10_000)
    post_transaction(
        idempotency_key=f"refund-{refund_id}-ledger",
        template=LedgerTemplate.REFUND_LANE2,
        order_id=order_id,
        refund_id=refund_id,
        escrow_release_ngwee=GROSS_NGEWEE,
        refund_to_customer_ngwee=GROSS_NGEWEE - 10_000,
        vendor_retained_ngwee=10_000,
        restocking_fee_ngwee=0,
        vendor_id=VENDOR_A,
    )
    assert _held()


def test_manual_release_without_a_refund_keeps_the_hold(db: PgConn) -> None:
    """The admin tool empties escrow with the same template but no refund row."""
    post_transaction(
        idempotency_key=f"manual-{uuid.uuid4()}",
        template=LedgerTemplate.REFUND_LANE1,
        order_id=_paid_order(db),
        refund_ngwee=GROSS_NGEWEE,
    )
    assert _held()


def test_reversed_refund_brings_the_hold_back(db: PgConn) -> None:
    order_id = _paid_order(db)
    refund_id = _refund(db, order_id, GROSS_NGEWEE)
    assert not _held()
    reverse_refund_ledger(refund_id=refund_id, order_id=order_id)
    assert _held()
