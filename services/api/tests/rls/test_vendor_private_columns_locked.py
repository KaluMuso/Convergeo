"""Browser roles cannot read vendors' payout numbers or other private columns.

P0 (11 Dec 2026): anon and authenticated held table-level SELECT on public.vendors and the
vendors_public_active_select policy exposes every active row, so the public key could read
payout_msisdn. Migration 20261212030000_lock_vendor_private_columns_from_browser_roles.sql
moves to column grants. This suite fails on the earlier schema.
"""

from __future__ import annotations

import pytest
from tests.rls.conftest import PgConn, RoleSession

PERMISSION_DENIED = "42501"

VENDOR_PRIVATE = (
    "payout_msisdn",
    "payout_rail",
    "payout_hold_until",
    "contact_email",
    "contact_phone",
    "whatsapp_msisdn",
    "caps_snapshot",
)
KYC_PRIVATE = ("momo_name_match", "reviewer_notes")


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize("column", VENDOR_PRIVATE)
def test_browser_roles_hold_no_select_on_private_vendor_columns(
    db: PgConn, role: str, column: str
) -> None:
    held = db.run(
        f"SELECT has_column_privilege('{role}', 'public.vendors', '{column}', 'SELECT')::int"
    )
    assert held.ok, held.error
    assert held.rows == ["0"], f"{role} can still SELECT vendors.{column}"


@pytest.mark.parametrize("column", VENDOR_PRIVATE)
def test_anon_cannot_read_private_vendor_column(as_anon: RoleSession, column: str) -> None:
    result = as_anon.execute(f"SELECT {column} FROM public.vendors WHERE status = 'active'")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED, f"{column}: {result.sqlstate} {result.error}"


def test_anon_cannot_read_payout_msisdn_via_star(as_anon: RoleSession) -> None:
    result = as_anon.execute("SELECT * FROM public.vendors LIMIT 1")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED


@pytest.mark.parametrize("persona", ["as_customer", "as_other_vendor"])
def test_signed_in_non_owner_cannot_read_payout_msisdn(
    persona: str, request: pytest.FixtureRequest
) -> None:
    session: RoleSession = request.getfixturevalue(persona)
    result = session.execute("SELECT payout_msisdn FROM public.vendors WHERE status = 'active'")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED


def test_public_vendor_columns_stay_readable_by_anon(as_anon: RoleSession) -> None:
    result = as_anon.execute("SELECT id, slug, display_name, status FROM public.vendors LIMIT 1")
    assert result.ok, result.error


def test_owner_lookup_columns_stay_readable_by_vendor(as_vendor: RoleSession) -> None:
    result = as_vendor.execute("SELECT id FROM public.vendors WHERE owner_user_id = auth.uid()")
    assert result.ok, result.error


@pytest.mark.parametrize("column", KYC_PRIVATE)
def test_authenticated_cannot_read_private_kyc_columns(as_vendor: RoleSession, column: str) -> None:
    result = as_vendor.execute(f"SELECT {column} FROM public.kyc_records")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED


@pytest.mark.parametrize("table", ["kyc_records", "intake_vendor_bindings"])
def test_anon_holds_no_privilege_on_kyc_and_intake_tables(db: PgConn, table: str) -> None:
    for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        held = db.run(f"SELECT has_table_privilege('anon', 'public.{table}', '{privilege}')::int")
        assert held.ok and held.rows == ["0"], f"anon still holds {privilege} on {table}"


def test_intake_bindings_msisdn_not_readable_by_authenticated(db: PgConn) -> None:
    held = db.run(
        "SELECT has_column_privilege('authenticated', "
        "'public.intake_vendor_bindings', 'msisdn', 'SELECT')::int"
    )
    assert held.ok and held.rows == ["0"]


def test_service_role_keeps_vendor_access(db: PgConn) -> None:
    for column in VENDOR_PRIVATE:
        held = db.run(
            "SELECT has_column_privilege('service_role', 'public.vendors', "
            f"'{column}', 'SELECT')::int"
        )
        assert held.ok and held.rows == ["1"], f"service_role lost vendors.{column}"


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_browser_roles_hold_no_select_on_vendor_location_phone(db: PgConn, role: str) -> None:
    # Migration 20261212190000: vendor_locations.phone_e164 was public via the active policy.
    held = db.run(
        f"SELECT has_column_privilege('{role}', 'public.vendor_locations', 'phone_e164', "
        "'SELECT')::int"
    )
    assert held.ok, held.error
    assert held.rows == ["0"], f"{role} can still SELECT vendor_locations.phone_e164"


def test_anon_cannot_read_vendor_location_phone(as_anon: RoleSession) -> None:
    result = as_anon.execute("SELECT phone_e164 FROM public.vendor_locations")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED, f"{result.sqlstate} {result.error}"


def test_public_vendor_location_columns_stay_readable_by_anon(as_anon: RoleSession) -> None:
    result = as_anon.execute("SELECT id, vendor_id, lat, lng FROM public.vendor_locations")
    assert result.ok, result.error


@pytest.mark.parametrize("persona", ["as_customer", "as_other_vendor", "as_vendor"])
def test_signed_in_users_cannot_read_vendor_location_phone(
    persona: str, request: pytest.FixtureRequest
) -> None:
    # Cross-vendor and own-vendor browser sessions alike: the phone goes through the API only.
    session: RoleSession = request.getfixturevalue(persona)
    result = session.execute("SELECT phone_e164 FROM public.vendor_locations")
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED, f"{persona}: {result.sqlstate} {result.error}"


def test_service_role_keeps_vendor_location_phone(db: PgConn) -> None:
    held = db.run(
        "SELECT has_column_privilege('service_role', 'public.vendor_locations', "
        "'phone_e164', 'SELECT')::int"
    )
    assert held.ok, held.error
    assert held.rows == ["1"], "service_role lost vendor_locations.phone_e164"
