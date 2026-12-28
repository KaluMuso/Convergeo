"""Browser roles keep only the direct access the apps use (migration 20261225110000).

The matrix probes the write verbs; this file covers the privileges behind them, column by
column, and the two row rules that changed.
"""

from __future__ import annotations

import pytest
from tests.rls.conftest import PERSONA_UIDS, Persona, PgConn, RoleSession, load_fixture_ids
from tests.rls.test_matrix import API_WRITTEN_TABLES

INTAKE_ALLOWLIST_KEY = "waha_intake_vendor_allowlist"

# Everything a browser role may not read on these tables. All other columns stay readable.
HIDDEN: dict[str, frozenset[str]] = {
    "ask_user_tiers": frozenset({"note"}),
    "events": frozenset(
        {
            "access_code_hash",
            "cancelled_by",
            "high_value_verified_at",
            "high_value_verified_by",
            "sponsor_review_pending",
        }
    ),
    "fx_rates": frozenset({"created_by", "source_reference", "vendor_margin_bps"}),
    "listing_evidence": frozenset({"reviewer_id", "reviewer_note"}),
    "offers": frozenset({"admin_note", "created_by", "updated_by"}),
    "points_ledger": frozenset({"actor", "idempotency_key", "note"}),
    "tickets": frozenset({"pin_hash", "qr_secret"}),
    "vendor_listings": frozenset(
        {
            "imei",
            "made_in_zambia_reference",
            "made_in_zambia_review_note",
            "made_in_zambia_reviewed_by",
            "price_tiers",
            "serial_number",
            "vin",
        }
    ),
    "vendor_plan_assignments": frozenset({"assigned_by", "billing_reference", "note"}),
    "vendor_plan_overrides": frozenset({"created_by", "reason"}),
}
ANON_READABLE = frozenset({"events", "fx_rates", "offers", "vendor_listings"})


@pytest.mark.parametrize("table", API_WRITTEN_TABLES)
def test_no_browser_role_holds_a_write_privilege(db: PgConn, table: str) -> None:
    result = db.run(
        "SELECT r || ':' || p FROM unnest(array['anon','authenticated']) r, "
        "unnest(array['INSERT','UPDATE','DELETE','TRUNCATE']) p "
        f"WHERE has_table_privilege(r, 'public.{table}', p) OR (p IN ('INSERT','UPDATE') "
        f"AND has_any_column_privilege(r, 'public.{table}', p))"
    )
    assert result.ok, result.error
    assert result.rows == []


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize("table", sorted(HIDDEN))
def test_unreadable_columns_are_exactly_the_hidden_ones(db: PgConn, table: str, role: str) -> None:
    result = db.run(
        "SELECT attname || '=' || "
        f"has_column_privilege('{role}', attrelid, attnum, 'SELECT')::int FROM pg_attribute "
        f"WHERE attrelid = 'public.{table}'::regclass AND attnum > 0 AND NOT attisdropped"
    )
    assert result.ok and result.rows, result.error
    columns = dict(row.split("=") for row in result.rows)
    unreadable = {name for name, readable in columns.items() if readable == "0"}
    if role == "anon" and table not in ANON_READABLE:
        assert unreadable == set(columns)
    else:
        assert unreadable == HIDDEN[table]


def test_a_later_column_is_unreadable_until_granted(db: PgConn) -> None:
    result = db.run(
        "BEGIN; ALTER TABLE public.vendor_listings ADD COLUMN scope_probe text; "
        "SELECT has_column_privilege('authenticated', 'public.vendor_listings', "
        "'scope_probe', 'SELECT')::int; ROLLBACK;"
    )
    assert result.ok, result.error
    assert "0" in result.rows


@pytest.mark.parametrize("persona", [Persona.CUSTOMER, Persona.VENDOR])
def test_a_signed_in_user_reads_only_the_intake_allowlist_setting(
    db: PgConn, persona: Persona
) -> None:
    total = db.run(
        f"SELECT count(*) FROM public.platform_config WHERE key <> '{INTAKE_ALLOWLIST_KEY}'"
    )
    assert total.ok and int(total.rows[0]) > 0, total.error
    result = db.run_as(
        "authenticated",
        "SELECT 'other=' || count(*) FROM public.platform_config "
        f"WHERE key <> '{INTAKE_ALLOWLIST_KEY}';",
        user_id=PERSONA_UIDS[persona],
    )
    assert result.ok, result.error
    assert "other=0" in result.rows


def test_the_intake_allowlist_setting_stays_readable(db: PgConn) -> None:
    result = db.run_as(
        "authenticated",
        "SELECT 'n=' || count(*) FROM public.platform_config "
        f"WHERE key = '{INTAKE_ALLOWLIST_KEY}';",
        user_id=PERSONA_UIDS[Persona.VENDOR],
    )
    assert result.ok, result.error
    assert "n=1" in result.rows


def test_admins_read_every_setting(db: PgConn, as_admin: RoleSession) -> None:
    total = db.run("SELECT count(*) FROM public.platform_config")
    seen = as_admin.execute("SELECT count(*) FROM public.platform_config")
    assert total.ok and seen.ok, seen.error
    assert seen.rows == total.rows


def test_open_requests_are_read_by_their_customer_not_by_shops(
    db: PgConn, as_customer: RoleSession, as_vendor: RoleSession, as_other_vendor: RoleSession
) -> None:
    job = load_fixture_ids()["jobs"]["open_job"]
    query = f"SELECT count(*) FROM public.jobs WHERE id = '{job}'"
    exists = db.run(query + " AND status = 'open'")
    assert exists.ok and exists.rows == ["1"], exists.error
    assert as_customer.execute(query).rows == ["1"]
    for shop in (as_vendor, as_other_vendor):
        assert shop.execute(query).rows == ["0"]
