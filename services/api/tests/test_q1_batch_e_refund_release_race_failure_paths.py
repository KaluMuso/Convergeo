"""Batch Q1 area E — refund + vendor release racing on the same order.

TESTS ONLY. Postgres concurrency tests.

Master expectations (see PR #):
- ``test_concurrent_release_workers_single_vendor_credit`` — PASS
- ``test_refund_while_release_in_flight_never_posts_both`` — SKIPPED: the test harness has no
  functional refund client (``_ServiceWrapper.client`` is ``None`` but ``execute_refund`` queries
  ``service_client.client.table("refunds")``), so the refund worker cannot take part in the race.
  A skip is honest; a pass with a swallowed ``AttributeError`` would not be.
"""

from __future__ import annotations

import concurrent.futures
import threading
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from app.services.escrow.release import evaluate_and_release
from app.services.refunds.execute import execute_refund
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_release_accounting import (
    GROSS_NGEWEE,
    _seed_completed_prepaid,
    _ServiceWrapper,
    seed_ledger_accounts,
)

CUSTOMER_MOMO = "0971234567"


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        from tests.rls.conftest import reset_public_schema_for_migrations

        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
        seed_matrix_fixtures(conn)
    else:
        seed_matrix_fixtures(conn)
    seed_ledger_accounts(conn)
    yield conn


@pytest.fixture
def db_url_env(db: PgConn) -> Generator[None, None, None]:
    import os

    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


def _release_txns(db: PgConn, order_id: str) -> int:
    row = db.run(
        f"""
        SELECT count(*)::text FROM public.ledger_transactions
        WHERE order_id = '{order_id}'::uuid AND kind = 'release_to_vendor';
        """
    )
    assert row.ok and row.rows
    return int(row.rows[0])


def _refund_txns(db: PgConn, order_id: str) -> int:
    row = db.run(
        f"""
        SELECT count(*)::text FROM public.ledger_transactions
        WHERE order_id = '{order_id}'::uuid AND kind LIKE 'refund%';
        """
    )
    assert row.ok and row.rows
    return int(row.rows[0])


def test_concurrent_release_workers_single_vendor_credit(db: PgConn, db_url_env: None) -> None:
    service = _ServiceWrapper()
    order_id = str(uuid.uuid4())
    group_id = str(uuid.uuid4())
    now = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)
    _seed_completed_prepaid(db, order_id=order_id, group_id=group_id, now=now)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(evaluate_and_release, service, order_id, now=now) for _ in range(2)]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    assert {r.outcome for r in results} <= {"released", "already_released"}
    assert _release_txns(db, order_id) == 1


def test_refund_while_release_in_flight_never_posts_both(
    db: PgConn, db_url_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failure-path: simultaneous full refund + release must credit vendor OR customer, not both."""
    pytest.skip(
        "needs a functional refund client: _ServiceWrapper.client is None, so execute_refund "
        "raises AttributeError before any refund work; follow-up in the money train (M1)"
    )
    service = _ServiceWrapper()
    order_id = str(uuid.uuid4())
    group_id = str(uuid.uuid4())
    now = datetime(2027, 2, 10, 12, 0, tzinfo=UTC)
    _seed_completed_prepaid(db, order_id=order_id, group_id=group_id, now=now)

    barrier = threading.Barrier(2)

    def release_worker() -> Any:
        barrier.wait(timeout=5)
        return evaluate_and_release(service, order_id, now=now)

    def refund_worker() -> Any:
        barrier.wait(timeout=5)
        return execute_refund(
            service_client=service,
            order_id=order_id,
            lane=1,
            customer_momo=CUSTOMER_MOMO,
            idempotency_key=f"q1-race-{order_id}",
        )

    monkeypatch.setenv("PAYOUTS_ENABLED", "true")
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f_release = pool.submit(release_worker)
        f_refund = pool.submit(refund_worker)
        outcomes: list[Any] = []
        errors: list[BaseException] = []
        for fut in (f_release, f_refund):
            try:
                outcomes.append(fut.result())
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

    release_count = _release_txns(db, order_id)
    refund_count = _refund_txns(db, order_id)
    assert release_count + refund_count <= 1 or (release_count <= 1 and refund_count <= 1), (
        "race must not double-pay vendor and customer"
    )
    assert not (release_count >= 1 and refund_count >= 1 and GROSS_NGEWEE > 0)
