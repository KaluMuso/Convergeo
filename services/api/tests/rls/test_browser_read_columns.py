"""Browser roles read only the allowlisted columns of review and activity tables.

Migration 20261225100000. Row visibility is covered by the matrix; this file covers the
columns, own-row likes, and that a column added later stays unreadable until granted.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from tests.rls.conftest import PERSONA_UIDS, Persona, PgConn, RoleSession, load_fixture_ids

PERMISSION_DENIED = "42501"

READABLE: dict[str, frozenset[str]] = {
    "kyc_records": frozenset(
        {
            "id",
            "vendor_id",
            "tier",
            "doc_storage_paths",
            "status",
            "reviewed_at",
            "created_at",
            "updated_at",
        }
    ),
    "business_buyers": frozenset(
        {
            "id",
            "user_id",
            "legal_name",
            "registration_no",
            "tpin",
            "status",
            "verified_at",
            "created_at",
            "updated_at",
        }
    ),
    "vendor_licences": frozenset(
        {
            "id",
            "vendor_id",
            "regulated_class",
            "regulator",
            "licence_number",
            "issued_on",
            "expires_on",
            "document_path",
            "status",
            "verified_at",
            "created_at",
            "updated_at",
            "expiry_date",
            "license_body",
        }
    ),
    "order_events": frozenset({"id", "order_id", "from_status", "to_status", "created_at"}),
}
STAFF_COLUMNS: tuple[tuple[str, str], ...] = (
    ("kyc_records", "reviewer_notes"),
    ("kyc_records", "decision_reason"),
    ("kyc_records", "lifecycle_reason"),
    ("kyc_records", "momo_name_match"),
    ("kyc_records", "reviewed_by"),
    ("business_buyers", "reviewer_notes"),
    ("vendor_licences", "reviewer_notes"),
    ("vendor_licences", "verified_by"),
    ("order_events", "note"),
    ("order_events", "actor"),
)
API_WRITTEN = ("business_buyers", "vendor_licences")


def _columns_with(db: PgConn, role: str, table: str, privilege: str) -> frozenset[str]:
    result = db.run(
        "SELECT attname FROM pg_attribute "
        f"WHERE attrelid = 'public.{table}'::regclass AND attnum > 0 AND NOT attisdropped "
        f"AND has_column_privilege('{role}', attrelid, attnum, '{privilege}')"
    )
    assert result.ok, result.error
    return frozenset(result.rows)


@pytest.mark.parametrize("table", sorted(READABLE))
def test_authenticated_reads_exactly_the_allowlist(db: PgConn, table: str) -> None:
    assert _columns_with(db, "authenticated", table, "SELECT") == READABLE[table]


@pytest.mark.parametrize("table", [*sorted(READABLE), "clip_likes"])
def test_anon_reads_nothing(db: PgConn, table: str) -> None:
    assert _columns_with(db, "anon", table, "SELECT") == frozenset()


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize("privilege", ["INSERT", "UPDATE", "DELETE"])
@pytest.mark.parametrize("table", API_WRITTEN)
def test_reviewed_records_are_written_only_by_the_api(
    db: PgConn, table: str, privilege: str, role: str
) -> None:
    whole = db.run(f"SELECT has_table_privilege('{role}', 'public.{table}', '{privilege}')::int")
    assert whole.ok and whole.rows == ["0"], whole.error
    if privilege != "DELETE":
        assert _columns_with(db, role, table, privilege) == frozenset()


@pytest.mark.parametrize("table", API_WRITTEN)
def test_reviewed_records_have_no_browser_write_policy(db: PgConn, table: str) -> None:
    result = db.run(
        "SELECT policyname FROM pg_policies WHERE schemaname = 'public' "
        f"AND tablename = '{table}' AND cmd <> 'SELECT'"
    )
    assert result.ok, result.error
    assert result.rows == []


@pytest.mark.parametrize("persona", ["as_customer", "as_vendor", "as_admin"])
@pytest.mark.parametrize(("table", "column"), STAFF_COLUMNS)
def test_signed_in_read_of_a_staff_column_is_refused(
    persona: str, table: str, column: str, request: pytest.FixtureRequest
) -> None:
    session: RoleSession = request.getfixturevalue(persona)
    result = session.execute(f"SELECT {column} FROM public.{table}")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED, f"{result.sqlstate} {result.error}"


@pytest.mark.parametrize("table", sorted(READABLE))
def test_service_role_keeps_every_column(db: PgConn, table: str) -> None:
    if table == "vendor_licences":
        # Its service_role grant comes from Supabase's default privileges, which a plain
        # Postgres replay does not have.
        held = db.run("SELECT has_table_privilege('service_role', 'vendor_licences', 'SELECT')")
        if held.ok and held.rows == ["f"]:
            pytest.skip("no Supabase default privileges in this database")
    every = db.run(
        "SELECT attname FROM pg_attribute "
        f"WHERE attrelid = 'public.{table}'::regclass AND attnum > 0 AND NOT attisdropped"
    )
    assert every.ok, every.error
    assert _columns_with(db, "service_role", table, "SELECT") == frozenset(every.rows)


@pytest.mark.parametrize("table", sorted(READABLE))
def test_a_new_column_is_not_readable_until_granted(db: PgConn, table: str) -> None:
    result = db.run(
        f"BEGIN; ALTER TABLE public.{table} ADD COLUMN added_later text; "
        f"SELECT 'readable=' || has_column_privilege('authenticated', 'public.{table}', "
        "'added_later', 'SELECT')::int; ROLLBACK;"
    )
    assert result.ok, result.error
    assert result.rows == ["readable=0"]


LICENCE_DETAILS = (
    ("regulated_class", "'alcohol'"),
    ("regulator", "'Another regulator'"),
    ("licence_number", "'CHANGED'"),
    ("issued_on", "date '2026-02-02'"),
    ("expires_on", "date '2099-01-01'"),
    ("document_path", "'licences/other.pdf'"),
)


@pytest.mark.parametrize("status", ["pending", "verified"])
def test_owner_reads_but_does_not_edit_a_licence(db: PgConn, status: str) -> None:
    licence = str(uuid4())
    vendor = load_fixture_ids()["vendors"]["shop_a"]
    owner = PERSONA_UIDS[Persona.VENDOR]
    seeded = db.run(
        "INSERT INTO public.vendor_licences "
        "(id, vendor_id, regulated_class, regulator, licence_number, expires_on, status) "
        f"VALUES ('{licence}', '{vendor}', 'read_columns_test', 'ZAMRA', 'ORIGINAL', "
        f"date '2030-01-01', '{status}')"
    )
    assert seeded.ok, seeded.error
    try:
        for column, value in LICENCE_DETAILS:
            edited = db.run_as(
                "authenticated",
                f"UPDATE public.vendor_licences SET {column} = {value} WHERE id = '{licence}';",
                user_id=owner,
            )
            assert not edited.ok, column
            assert edited.sqlstate == PERMISSION_DENIED, f"{column}: {edited.error}"
        seen = db.run_as(
            "authenticated",
            "SELECT licence_number || '|' || status FROM public.vendor_licences "
            f"WHERE id = '{licence}';",
            user_id=owner,
        )
        assert seen.ok and seen.rows == [f"ORIGINAL|{status}"], seen.error
    finally:
        db.run(f"DELETE FROM public.vendor_licences WHERE id = '{licence}'")


def test_public_like_total_stays_readable(db: PgConn) -> None:
    assert "like_count" in _columns_with(db, "anon", "video_clips", "SELECT")


def test_each_user_sees_only_their_own_likes(db: PgConn) -> None:
    clip = str(uuid4())
    vendor = load_fixture_ids()["vendors"]["shop_a"]
    mine = PERSONA_UIDS[Persona.CUSTOMER]
    theirs = PERSONA_UIDS[Persona.OTHER_CUSTOMER]
    seeded = db.run(
        "BEGIN; INSERT INTO public.video_clips "
        "(id, vendor_id, cloudinary_public_id, caption, status) "
        f"VALUES ('{clip}', '{vendor}', 'clips/{clip}', 'c', 'published'); "
        "INSERT INTO public.clip_likes (clip_id, user_id) "
        f"VALUES ('{clip}', '{mine}'), ('{clip}', '{theirs}'); "
        # A shopper may like a clip only if they can see it, so the shop joins the pilot.
        f"INSERT INTO public.clip_pilot_vendors (vendor_id, note) VALUES ('{vendor}', '{clip}') "
        "ON CONFLICT DO NOTHING; COMMIT;"
    )
    assert seeded.ok, seeded.error
    try:
        seen = db.run_as(
            "authenticated",
            f"SELECT user_id::text FROM public.clip_likes WHERE clip_id = '{clip}';",
            user_id=mine,
        )
        assert seen.ok, seen.error
        assert mine in seen.rows
        assert theirs not in seen.rows

        added_and_removed = db.run_as(
            "authenticated",
            f"DELETE FROM public.clip_likes WHERE clip_id = '{clip}' AND user_id = '{mine}'; "
            f"INSERT INTO public.clip_likes (clip_id, user_id) VALUES ('{clip}', '{mine}'); "
            f"SELECT 'n=' || count(*) FROM public.clip_likes WHERE clip_id = '{clip}';",
            user_id=mine,
        )
        assert added_and_removed.ok, added_and_removed.error
        assert "n=1" in added_and_removed.rows
    finally:
        db.run(
            f"BEGIN; DELETE FROM public.video_clips WHERE id = '{clip}'; "
            f"DELETE FROM public.clip_pilot_vendors WHERE note = '{clip}'; COMMIT;"
        )
