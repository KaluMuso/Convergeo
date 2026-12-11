"""Postgres-backed checks for the dispute "Release to vendor" path (Duet #3, review MEDs).

Skipped when no Postgres is reachable (same harness as test_release.py).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from app.errors import AppError
from app.services.disputes.service import _refuse_refund_after_release
from app.services.escrow.release import evaluate_and_release
from app.services.ledger.engine import account_balance_ngwee
from app.services.orders.state import SYSTEM_ACTOR_ID
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_disputes import _insert_dispute
from tests.test_release import (
    _SERVICE,
    NET_NGEWEE,
    VENDOR_PAYABLE_ID,
    _insert_order,
    _insert_order_event,
    _release_txn_count,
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
def _db_url_env(db: PgConn) -> Generator[None, None, None]:
    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


NOW = datetime(2026, 7, 20, 0, 0, tzinfo=UTC)


def _delivered_order(db: PgConn, *, hours_ago: float = 1.0) -> str:
    """Delivered one hour ago: the auto-release timer has NOT elapsed."""
    order_id = str(uuid.uuid4())
    _insert_order(db, order_id=order_id, group_id=str(uuid.uuid4()), status="delivered")
    _insert_order_event(
        db,
        order_id=order_id,
        from_status="shipped",
        to_status="delivered",
        actor=SYSTEM_ACTOR_ID,
        created_at=NOW - timedelta(hours=hours_ago),
    )
    seed_escrow_for_order(db, suffix=order_id)
    return order_id


def test_open_dispute_without_resolving_id_still_holds(db: PgConn) -> None:
    order_id = _delivered_order(db)
    _insert_dispute(db, order_id=order_id, status="under_review")
    result = evaluate_and_release(_SERVICE, order_id, now=NOW)
    assert (result.outcome, result.reason) == ("held", "dispute_open")
    assert _release_txn_count(db, order_id) == 0


def test_second_open_dispute_still_holds_the_release(db: PgConn) -> None:
    order_id = _delivered_order(db)
    resolving = _insert_dispute(db, order_id=order_id, status="under_review")
    _insert_dispute(db, order_id=order_id, status="open")  # a different dispute
    result = evaluate_and_release(_SERVICE, order_id, now=NOW, resolving_dispute_id=resolving)
    assert (result.outcome, result.reason) == ("held", "dispute_open")
    assert _release_txn_count(db, order_id) == 0


def test_resolving_dispute_releases_exactly_once_with_correct_amount(db: PgConn) -> None:
    order_id = _delivered_order(db)  # timers not met: only the admin decision releases
    resolving = _insert_dispute(db, order_id=order_id, status="under_review")
    payable_before = account_balance_ngwee(VENDOR_PAYABLE_ID)

    first = evaluate_and_release(_SERVICE, order_id, now=NOW, resolving_dispute_id=resolving)
    assert first.outcome == "released"
    assert first.net_ngwee == NET_NGEWEE
    assert _release_txn_count(db, order_id) == 1
    assert account_balance_ngwee(VENDOR_PAYABLE_ID) == payable_before - NET_NGEWEE

    again = evaluate_and_release(_SERVICE, order_id, now=NOW, resolving_dispute_id=resolving)
    assert again.outcome == "already_released"
    assert _release_txn_count(db, order_id) == 1
    assert account_balance_ngwee(VENDOR_PAYABLE_ID) == payable_before - NET_NGEWEE


def test_refund_refused_once_release_posted_but_allowed_before(db: PgConn) -> None:
    order_id = _delivered_order(db)
    resolving = _insert_dispute(db, order_id=order_id, status="under_review")
    for decision in ("resolved_refund", "resolved_partial"):
        _refuse_refund_after_release(_SERVICE, order_id=order_id, decision=decision)  # type: ignore[arg-type]

    evaluate_and_release(_SERVICE, order_id, now=NOW, resolving_dispute_id=resolving)

    for decision in ("resolved_refund", "resolved_partial"):
        with pytest.raises(AppError) as exc:
            _refuse_refund_after_release(_SERVICE, order_id=order_id, decision=decision)  # type: ignore[arg-type]
        assert exc.value.code == "dispute_release_already_posted"
        assert exc.value.http_status == 409
