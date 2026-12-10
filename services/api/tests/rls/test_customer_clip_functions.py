"""M17 customer clips — guarded RPCs and separate cost guard."""

from __future__ import annotations

import uuid

import pytest
from tests.rls.conftest import PgConn

CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
MONTH_KEY = "2099-01"


def _service_role_sql(statement: str) -> str:
    return f"""
    BEGIN;
    SET LOCAL role service_role;
    SET LOCAL "request.jwt.claims" = '{{"role":"service_role"}}';
    {statement}
    COMMIT;
    """


def _seed_clip(db: PgConn, *, owner_id: str, status: str) -> str:
    clip_id = str(uuid.uuid4())
    result = db.run(
        f"""
        BEGIN;
        INSERT INTO public.customer_clips (id, owner_user_id, status, duration_s)
        VALUES ('{clip_id}', '{owner_id}', '{status}', 10);
        COMMIT;
        """
    )
    assert result.ok, result.error
    return clip_id


def _cleanup_clip(db: PgConn, clip_id: str) -> None:
    db.run(
        f"BEGIN; DELETE FROM public.customer_clip_reports WHERE clip_id = '{clip_id}'; "
        f"DELETE FROM public.customer_clips WHERE id = '{clip_id}'; COMMIT;"
    )


@pytest.mark.parametrize(
    ("from_status", "to_status", "reason"),
    [
        ("draft", "published", None),
        ("pending", "draft", None),
    ],
)
def test_transition_customer_clip_rejects_invalid_moves(
    db: PgConn, from_status: str, to_status: str, reason: str | None
) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status=from_status)
    try:
        reason_sql = "NULL" if reason is None else f"'{reason}'"
        result = db.run(
            _service_role_sql(
                f"SELECT public.transition_customer_clip("
                f"'{clip_id}'::uuid, '{to_status}', '{CUSTOMER_A}'::uuid, {reason_sql});"
            )
        )
        assert not result.ok
        assert "customer_clip_invalid_transition" in (result.error or "")
    finally:
        _cleanup_clip(db, clip_id)


def test_transition_customer_clip_requires_reason_for_rejection(db: PgConn) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="screening")
    try:
        result = db.run(
            _service_role_sql(
                f"SELECT public.transition_customer_clip("
                f"'{clip_id}'::uuid, 'rejected', '{CUSTOMER_A}'::uuid, NULL);"
            )
        )
        assert not result.ok
        assert "customer_clip_reason_required" in (result.error or "")
    finally:
        _cleanup_clip(db, clip_id)


def test_transition_customer_clip_requires_media_before_publish(db: PgConn) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="pending")
    try:
        result = db.run(
            _service_role_sql(
                f"SELECT public.transition_customer_clip("
                f"'{clip_id}'::uuid, 'published', '{CUSTOMER_A}'::uuid, NULL);"
            )
        )
        assert not result.ok
        assert "customer_clip_media_not_ready" in (result.error or "")
    finally:
        _cleanup_clip(db, clip_id)


def _count_rows(db: PgConn, table: str) -> int:
    result = db.run(f"SELECT count(*)::text FROM public.{table}")
    assert result.ok, result.error
    return int(result.rows[0])


def test_customer_clip_record_spend_does_not_touch_vendor_clip_spend(db: PgConn) -> None:
    month = "2099-02"
    vendor_before = _count_rows(db, "clip_spend_monthly")
    customer_before = _count_rows(db, "customer_clip_spend_monthly")
    result = db.run(
        _service_role_sql(
            "SELECT public.customer_clip_record_spend("
            f"'{month}', 1000::bigint, 1, 0::bigint, 3000000::bigint);"
        )
    )
    assert result.ok, result.error
    assert _count_rows(db, "clip_spend_monthly") == vendor_before
    assert _count_rows(db, "customer_clip_spend_monthly") == customer_before + 1
    db.run(f"DELETE FROM public.customer_clip_spend_monthly WHERE month_key = '{month}';")


def test_clip_record_spend_does_not_touch_customer_clip_spend(db: PgConn) -> None:
    month = "2099-03"
    vendor_before = _count_rows(db, "clip_spend_monthly")
    customer_before = _count_rows(db, "customer_clip_spend_monthly")
    result = db.run(
        _service_role_sql(
            "SELECT public.clip_record_spend("
            f"'{month}', 1000::bigint, 1, 0::bigint, 3000000::bigint);"
        )
    )
    assert result.ok, result.error
    assert _count_rows(db, "customer_clip_spend_monthly") == customer_before
    assert _count_rows(db, "clip_spend_monthly") >= vendor_before
    db.run(f"DELETE FROM public.clip_spend_monthly WHERE month_key = '{month}';")


def test_customer_clip_spend_guard_re_arms_after_admin_reset(db: PgConn) -> None:
    cap = 1_000_000
    trip = db.run(
        _service_role_sql(
            "SELECT public.customer_clip_record_spend("
            f"'{MONTH_KEY}', {cap}::bigint, 1, 0::bigint, {cap}::bigint);"
        )
    )
    assert trip.ok, trip.error
    killed = db.run(
        f"SELECT killed_at IS NOT NULL::text FROM public.customer_clip_spend_monthly "
        f"WHERE month_key = '{MONTH_KEY}'"
    )
    assert killed.ok and killed.rows == ["true"]

    reset = db.run(_service_role_sql(f"SELECT public.reset_customer_clip_kill_switch('{MONTH_KEY}');"))
    assert reset.ok and reset.rows == ["t"]

    open_again = db.run(
        f"SELECT killed_at IS NULL OR admin_reset_at >= killed_at "
        f"FROM public.customer_clip_spend_monthly WHERE month_key = '{MONTH_KEY}'"
    )
    assert open_again.ok and open_again.rows == ["t"]

    re_trip = db.run(
        _service_role_sql(
            "SELECT public.customer_clip_record_spend("
            f"'{MONTH_KEY}', 1::bigint, 0, 0::bigint, {cap}::bigint);"
        )
    )
    assert re_trip.ok, re_trip.error
    after = db.run(
        f"SELECT killed_at IS NOT NULL AND admin_reset_at IS NOT NULL AND killed_at >= admin_reset_at "
        f"FROM public.customer_clip_spend_monthly WHERE month_key = '{MONTH_KEY}'"
    )
    assert after.ok and after.rows == ["t"]
    db.run(
        f"DELETE FROM public.customer_clip_spend_monthly WHERE month_key = '{MONTH_KEY}';"
    )


def test_customer_clip_record_spend_migration_re_arms_the_sql_guard() -> None:
    from pathlib import Path

    sql = (
        Path(__file__).resolve().parents[3]
        / "supabase/migrations/20261210120000_customer_clips.sql"
    ).read_text()
    body = sql.split("create or replace function public.customer_clip_record_spend", 1)[1]
    assert "set killed_at = timezone('utc', now())" in body or "set killed_at = now()" in body
    assert "admin_reset_at >= killed_at" in body
    assert "coalesce(killed_at" not in body