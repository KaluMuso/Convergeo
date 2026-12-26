"""Batch Q1 area C — service booking escrow → auto-confirm → release once.

TESTS ONLY. Postgres module tests.

Master expectations (see PR #):
- ``test_auto_confirm_after_window_releases_exactly_once`` — PASS
- ``test_confirm_before_provider_complete_never_releases`` — PASS
- ``test_service_order_release_before_completion_blocked`` — PASS
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta
from typing import Any

import pytest
from app.errors import AppError
from app.routers.job_completion import (
    auto_confirm_due_jobs,
    confirm_job_completion,
    mark_job_complete,
)
from app.services.escrow.release import evaluate_and_release
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_job_completion import (
    CUSTOMER_A,
    _accept,
    _fund_required_legs,
    _marker_at,
    _order_status,
    _release_count,
    _vendor_owner,
)

_SERVICE: Any = type("_S", (), {"client": None})()


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    from tests.test_job_completion import _seed_platform_accounts

    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("DROP SCHEMA IF EXISTS auth CASCADE")
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    _seed_platform_accounts(conn)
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


def _job_id_for_order(db: PgConn, order_id: str) -> str:
    row = db.run(
        f"""
        SELECT ois.job_id::text FROM public.order_item_services ois
        JOIN public.order_items oi ON oi.id = ois.order_item_id
        WHERE oi.order_id = '{order_id}' AND oi.item_kind = 'service_deposit'
        LIMIT 1;
        """
    )
    assert row.ok and row.rows
    return row.rows[0]


def test_auto_confirm_after_window_releases_exactly_once(
    db: PgConn, db_url_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # This older fixture funds the job after "done"; the paid-first rule has its own tests.
    monkeypatch.setattr("app.routers.job_completion._deposit_paid", lambda _order_id: True)
    accepted = _accept(db, total=280_000)
    job_id = _job_id_for_order(db, accepted.order_id)
    provider = _vendor_owner(db, accepted.vendor_id)
    mark_job_complete(job_id, provider)
    _fund_required_legs(db, accepted, job_id)
    marked_at = _marker_at(db, job_id)

    auto_confirm_due_jobs(now=marked_at + timedelta(hours=47))
    assert _release_count(db, accepted.order_id) == 0

    auto_confirm_due_jobs(now=marked_at + timedelta(hours=49))
    assert _order_status(db, accepted.order_id) == "completed"
    assert _release_count(db, accepted.order_id) == 1

    auto_confirm_due_jobs(now=marked_at + timedelta(hours=80))
    assert _release_count(db, accepted.order_id) == 1


def test_confirm_before_provider_complete_never_releases(db: PgConn, db_url_env: None) -> None:
    accepted = _accept(db)
    job_id = _job_id_for_order(db, accepted.order_id)

    with pytest.raises(AppError) as exc:
        confirm_job_completion(job_id, actor_id=CUSTOMER_A)
    assert exc.value.http_status == 409
    assert _release_count(db, accepted.order_id) == 0


def test_service_order_release_before_completion_blocked(db: PgConn, db_url_env: None) -> None:
    """Failure path: escrow engine must not release before job completion flow."""
    from datetime import UTC, datetime

    accepted = _accept(db, total=195_000)
    result = evaluate_and_release(_SERVICE, accepted.order_id, now=datetime.now(UTC))
    assert result.outcome != "released"
    assert _release_count(db, accepted.order_id) == 0
