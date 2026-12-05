"""Lane-1 accept ledger preflight — needs Postgres with migrations."""

from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from app.services.ledger.engine import ensure_vendor_ledger_accounts, resolve_account_id
from app.services.ledger.templates import AccountRef
from tests.rls.conftest import (
    PERSONA_UIDS,
    Persona,
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    try:
        url = resolve_db_url()
        conn = PgConn(url)
        ping = conn.run("SELECT 1")
    except FileNotFoundError:
        pytest.skip("psql not available")
    if not ping.ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("DROP SCHEMA IF EXISTS auth CASCADE")
        try:
            apply_migrations(conn)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"migrations unavailable: {exc}")
    seed_matrix_fixtures(conn)
    yield conn


def test_ensure_vendor_ledger_accounts_provisions_payable_and_cod(db: PgConn) -> None:
    vendor_id = str(uuid.uuid4())
    owner_id = PERSONA_UIDS[Persona.VENDOR]  # seeded auth user (FK on owner)
    slug = f"ledger-{vendor_id[:8]}"
    inserted = db.run(
        f"""
        INSERT INTO public.vendors (id, owner_user_id, slug, display_name, status)
        VALUES ('{vendor_id}'::uuid, '{owner_id}'::uuid, '{slug}', 'Ledger QA', 'active');
        """
    )
    assert inserted.ok, inserted.error

    before = db.run(
        f"""
        SELECT count(*)::text FROM public.ledger_accounts
        WHERE vendor_id = '{vendor_id}'::uuid;
        """
    )
    assert before.ok and before.rows
    assert int(before.rows[0]) == 0

    created = ensure_vendor_ledger_accounts(vendor_id)
    assert created == 2

    resolve_account_id(AccountRef("vendor_payable", vendor_id))
    resolve_account_id(AccountRef("cod_receivable", vendor_id))

    again = ensure_vendor_ledger_accounts(vendor_id)
    assert again == 0
