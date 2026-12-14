"""Postgres-backed checks for the manual escrow release cap (money review HIGH/MED).

Skipped when no Postgres is reachable (same harness as test_dispute_release_pg.py).
"""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Generator

import pytest
from app.errors import AppError
from app.routers.admin_orders import post_manual_escrow_transaction
from app.services.escrow.release_accounting import release_remainder_snapshot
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
def _db_url_env(db: PgConn) -> Generator[None, None, None]:
    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


def _funded_order(db: PgConn) -> str:
    order_id = str(uuid.uuid4())
    _insert_order(db, order_id=order_id, group_id=str(uuid.uuid4()), status="delivered")
    seed_escrow_for_order(db, suffix=order_id)
    return order_id


def _release(order_id: str, amount: int, reason: str) -> None:
    post_manual_escrow_transaction(
        order_id=order_id,
        operation="release",
        amount_ngwee=amount,
        reason=reason,
        confirmation_phrase="MANUAL ESCROW",
        actor_id=str(uuid.uuid4()),
        service_client=None,  # type: ignore[arg-type]
    )


def _held(order_id: str) -> int:
    return release_remainder_snapshot(order_id)[0]


def test_release_is_reduced_by_the_previous_release_and_boundary_is_exact(db: PgConn) -> None:
    order_id = _funded_order(db)
    assert _held(order_id) == GROSS_NGEWEE
    _release(order_id, 120_000, "first release")
    assert _held(order_id) == GROSS_NGEWEE - 120_000
    with pytest.raises(AppError) as exc:
        _release(order_id, GROSS_NGEWEE - 120_000 + 1, "second release one over")
    assert exc.value.code == "escrow_release_exceeds_held"
    assert exc.value.http_status == 409
    assert _held(order_id) == GROSS_NGEWEE - 120_000  # nothing posted
    _release(order_id, GROSS_NGEWEE - 120_000, "second release exact")
    assert _held(order_id) == 0


def test_two_concurrent_releases_that_fit_alone_cannot_both_post(db: PgConn) -> None:
    order_id = _funded_order(db)
    each = GROSS_NGEWEE * 6 // 10  # each fits alone, together they exceed held
    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def worker(tag: str) -> None:
        barrier.wait()
        try:
            _release(order_id, each, f"concurrent {tag}")
            outcomes.append("posted")
        except AppError as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=worker, args=(t,)) for t in ("a", "b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["escrow_release_exceeds_held", "posted"]
    assert _held(order_id) == GROSS_NGEWEE - each
