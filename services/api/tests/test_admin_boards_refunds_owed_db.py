# ruff: noqa: E501  (inline SQL statements read better unwrapped)
"""Real-Postgres check for the refunds-owed board query (no table doubles).

Runs only against a disposable migrated LOCAL database with REFUNDS_OWED_ISOLATED_DB=1
(for example SUPABASE_DB_URL=postgresql:///vergeo5_ads_test).
"""

from __future__ import annotations

import json
import os
from collections.abc import Generator
from urllib.parse import urlparse

import pytest
from app.routers.admin_boards_refunds_owed import _OWED_SQL
from tests.rls.conftest import PgConn, apply_migrations, schema_ready, seed_matrix_fixtures

pytestmark = pytest.mark.skipif(
    os.environ.get("REFUNDS_OWED_ISOLATED_DB") != "1",
    reason="Disposable DB attestation required (REFUNDS_OWED_ISOLATED_DB=1)",
)

# A seeded order whose checkout group has a successful payment.
PAID_ORDER = "c2000000-0000-0000-0000-000000000001"
UNPAID_ORDER = "c2000000-0000-0000-0000-000000000002"
BYPASS = "SET session_replication_role = replica; "


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = os.environ.get("SUPABASE_DB_URL", "postgresql:///vergeo5_ads_test")
    assert urlparse(url).hostname in {"127.0.0.1", "localhost", "::1", None}, "Local DB only"
    conn = PgConn(url)
    assert conn.run("SELECT 1").ok, "Actual PostgreSQL is required"
    if not schema_ready(conn):
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    yield conn


@pytest.fixture(autouse=True)
def _clean(db: PgConn) -> Generator[None, None, None]:
    def reset() -> None:
        result = db.run(
            BYPASS
            + f"UPDATE public.orders SET status = 'confirmed', cod = false WHERE id = '{PAID_ORDER}'; "
            + f"DELETE FROM public.order_events WHERE order_id = '{PAID_ORDER}' AND note = 'refunds-owed-test'; "
            + f"DELETE FROM public.refunds WHERE order_id = '{PAID_ORDER}'; "
            + f"UPDATE public.orders SET status = 'placed' WHERE id = '{UNPAID_ORDER}'; "
        )
        assert result.ok, result.error

    reset()
    yield
    reset()


def _cancel(db: PgConn, order_id: str, hours_ago: int) -> None:
    result = db.run(
        BYPASS
        + f"UPDATE public.orders SET status = 'cancelled' WHERE id = '{order_id}'; "
        + "INSERT INTO public.order_events (order_id, from_status, to_status, note, created_at) "
        + f"VALUES ('{order_id}', 'confirmed', 'cancelled', 'refunds-owed-test', now() - interval '{hours_ago} hours');"
    )
    assert result.ok, result.error


def _owed(db: PgConn) -> list[dict[str, object]]:
    result = db.run(_OWED_SQL.strip())
    assert result.ok, result.error
    rows = json.loads(result.rows[0])
    return [row for row in rows if row["order_id"] == PAID_ORDER or row["order_id"] == UNPAID_ORDER]


def test_a_cancelled_paid_order_is_listed_with_its_deadline(db: PgConn) -> None:
    _cancel(db, PAID_ORDER, hours_ago=2)
    rows = _owed(db)
    assert [row["order_id"] for row in rows] == [PAID_ORDER]
    assert rows[0]["refund_started"] is False
    assert rows[0]["due_at"] > rows[0]["cancelled_at"]


def test_an_order_that_is_not_cancelled_is_not_listed(db: PgConn) -> None:
    assert _owed(db) == []


def test_a_cancelled_order_nobody_paid_for_is_not_listed(db: PgConn) -> None:
    _cancel(db, UNPAID_ORDER, hours_ago=2)
    assert _owed(db) == []


def test_a_cash_order_is_not_listed(db: PgConn) -> None:
    _cancel(db, PAID_ORDER, hours_ago=2)
    assert db.run(BYPASS + f"UPDATE public.orders SET cod = true WHERE id = '{PAID_ORDER}'").ok
    assert _owed(db) == []


def test_a_completed_refund_takes_the_order_off_the_list(db: PgConn) -> None:
    _cancel(db, PAID_ORDER, hours_ago=2)
    result = db.run(
        BYPASS
        + "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key) "
        + f"VALUES ('{PAID_ORDER}', 1, 1000, 'completed', 'refunds-owed-test')"
    )
    assert result.ok, result.error
    assert _owed(db) == []


def test_a_started_refund_keeps_the_order_listed_and_says_so(db: PgConn) -> None:
    _cancel(db, PAID_ORDER, hours_ago=2)
    result = db.run(
        BYPASS
        + "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key) "
        + f"VALUES ('{PAID_ORDER}', 1, 1000, 'manual_review', 'refunds-owed-test')"
    )
    assert result.ok, result.error
    rows = _owed(db)
    assert len(rows) == 1
    assert rows[0]["refund_started"] is True
