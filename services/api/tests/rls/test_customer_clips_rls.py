"""M17 customer clips — RLS failure paths and structural guarantees."""

from __future__ import annotations

import uuid

import pytest
from tests.rls.conftest import PgConn, RoleSession

CUSTOMER_CLIP_TABLES: tuple[str, ...] = (
    "customer_clip_consents",
    "customer_clips",
    "customer_clip_reports",
    "customer_clip_spend_monthly",
)

NON_PUBLIC_STATUSES: tuple[str, ...] = (
    "draft",
    "screening",
    "pending",
    "rejected",
    "taken_down",
)

CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B = "22222222-2222-2222-2222-222222222222"


def _as_bool(value: str) -> bool:
    return value.lower() in {"t", "true", "1"}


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


def test_every_customer_clip_table_forces_rls(db: PgConn) -> None:
    quoted = ",".join(f"'{t}'" for t in CUSTOMER_CLIP_TABLES)
    result = db.run(
        f"""
        SELECT c.relname || '|' || c.relrowsecurity || '|' || c.relforcerowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname IN ({quoted})
        ORDER BY 1
        """
    )
    assert result.ok, result.error
    for row in result.rows:
        name, rls_raw, force_raw = row.split("|")
        assert _as_bool(rls_raw), f"{name}: relrowsecurity expected true"
        assert _as_bool(force_raw), f"{name}: relforcerowsecurity expected true"


def test_view_count_is_not_client_writable(db: PgConn) -> None:
    result = db.run(
        """
        SELECT grantee
        FROM information_schema.column_privileges
        WHERE table_schema = 'public'
          AND table_name = 'customer_clips'
          AND privilege_type = 'UPDATE'
          AND grantee IN ('anon', 'authenticated')
          AND column_name = 'view_count'
        """
    )
    assert result.ok, result.error
    assert result.rows == []


def test_status_is_not_client_writable(db: PgConn) -> None:
    result = db.run(
        """
        SELECT grantee
        FROM information_schema.column_privileges
        WHERE table_schema = 'public'
          AND table_name = 'customer_clips'
          AND privilege_type = 'UPDATE'
          AND grantee IN ('anon', 'authenticated')
          AND column_name = 'status'
        """
    )
    assert result.ok, result.error
    assert result.rows == []


def test_customer_clips_have_no_client_insert_grant(db: PgConn) -> None:
    result = db.run(
        """
        SELECT count(*)::text FROM information_schema.role_table_grants
         WHERE table_schema = 'public' AND table_name = 'customer_clips'
           AND grantee IN ('anon', 'authenticated')
           AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE');
        """
    )
    assert result.ok, result.error
    assert result.rows and result.rows[-1] == "0"


@pytest.mark.parametrize("status", NON_PUBLIC_STATUSES)
def test_anon_cannot_see_a_non_published_customer_clip(
    db: PgConn, as_anon: RoleSession, status: str
) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status=status)
    try:
        result = as_anon.execute(
            f"SELECT id FROM public.customer_clips WHERE id = '{clip_id}'"
        )
        assert result.ok, result.error
        assert result.rows == [], f"anon could see a {status} customer clip"
    finally:
        _cleanup_clip(db, clip_id)


def test_anon_can_see_a_published_customer_clip(db: PgConn, as_anon: RoleSession) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="published")
    try:
        result = as_anon.execute(
            f"SELECT id FROM public.customer_clips WHERE id = '{clip_id}'"
        )
        assert result.ok, result.error
        assert result.rows == [clip_id]
    finally:
        _cleanup_clip(db, clip_id)


def test_owner_sees_own_draft_other_customer_does_not(
    db: PgConn, as_customer: RoleSession, as_other_customer: RoleSession
) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="draft")
    try:
        owner = as_customer.execute(
            f"SELECT id FROM public.customer_clips WHERE id = '{clip_id}'"
        )
        assert owner.ok and owner.rows == [clip_id]

        other = as_other_customer.execute(
            f"SELECT id FROM public.customer_clips WHERE id = '{clip_id}'"
        )
        assert other.ok, other.error
        assert other.rows == []
    finally:
        _cleanup_clip(db, clip_id)


def test_takedown_hides_customer_clip_immediately(db: PgConn, as_anon: RoleSession) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="published")
    try:
        assert as_anon.execute(
            f"SELECT id FROM public.customer_clips WHERE id = '{clip_id}'"
        ).rows == [clip_id]

        moved = db.run(
            f"""
            BEGIN;
            SELECT set_config('vergeo.customer_clip_transition', '1', true);
            UPDATE public.customer_clips SET status = 'taken_down', taken_down_at = now()
            WHERE id = '{clip_id}';
            COMMIT;
            """
        )
        assert moved.ok, moved.error

        after = as_anon.execute(
            f"SELECT id FROM public.customer_clips WHERE id = '{clip_id}'"
        )
        assert after.ok and after.rows == []
    finally:
        _cleanup_clip(db, clip_id)


def test_customer_clip_reports_are_not_client_readable_or_writable(
    db: PgConn,
    as_anon: RoleSession,
    as_customer: RoleSession,
) -> None:
    for session in (as_anon, as_customer):
        assert not session.execute("SELECT count(*) FROM public.customer_clip_reports").ok
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="published")
    try:
        insert = as_customer.execute(
            f"INSERT INTO public.customer_clip_reports (clip_id, reporter_id, reason) "
            f"VALUES ('{clip_id}', '{CUSTOMER_B}', 'spam')"
        )
        assert not insert.ok
    finally:
        _cleanup_clip(db, clip_id)


def test_owner_user_id_is_not_client_selectable(
    db: PgConn, as_anon: RoleSession, as_customer: RoleSession
) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="published")
    try:
        for session in (as_anon, as_customer):
            result = session.execute(
                f"SELECT owner_user_id FROM public.customer_clips WHERE id = '{clip_id}'"
            )
            assert not result.ok
            assert "permission denied" in (result.error or "").lower()
    finally:
        _cleanup_clip(db, clip_id)


def test_authenticated_cannot_update_status_or_owner_user_id(
    db: PgConn, as_customer: RoleSession
) -> None:
    clip_id = _seed_clip(db, owner_id=CUSTOMER_A, status="draft")
    try:
        status = as_customer.execute(
            f"UPDATE public.customer_clips SET status = 'published' WHERE id = '{clip_id}'"
        )
        assert not status.ok

        owner = as_customer.execute(
            f"UPDATE public.customer_clips SET owner_user_id = '{CUSTOMER_B}' "
            f"WHERE id = '{clip_id}'"
        )
        assert not owner.ok
    finally:
        _cleanup_clip(db, clip_id)


def test_clips_customer_flag_defaults_off(db: PgConn) -> None:
    result = db.run(
        """
        SELECT enabled::text FROM public.feature_flags WHERE flag = 'clips_customer'
        """
    )
    assert result.ok and result.rows == ["false"]


def test_customer_monthly_cap_config_defaults_to_three(db: PgConn) -> None:
    result = db.run(
        """
        SELECT value::text FROM public.platform_config
         WHERE key = 'clip_customer_monthly_cap_usd'
        """
    )
    assert result.ok and result.rows == ["3"]