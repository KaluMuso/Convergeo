"""Real-Postgres proof that the expired-licence sweep is a dry run by default.

Builds a scratch database with the minimum parent tables, applies the real
``vendor_licences`` migrations (0084, 0093), then runs the real sweep code against it:

* a dry run (the default) changes no rows at all (vendors, listings, audit log) and
  reports the shop it would suspend with the right listing count,
* a real run (``dry_run=False``) suspends only the shop with an expired verified licence,
  hides its active and paused listings, and writes one audit row,
* a second real run changes nothing more.

DSN: ``LICENCE_SWEEP_PG_DSN`` (a superuser DSN; a scratch database is created and dropped),
else the local socket / Supabase local stack default. ``LICENCE_SWEEP_PG_REQUIRED=1`` makes a
missing database a failure instead of a skip.
"""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import Generator
from datetime import date
from pathlib import Path

import app.main  # noqa: F401  (loads the app first; avoids a circular import in tasks)
import pytest
from app.services.db import reset_pools
from app.tasks.sweepers import sweep_expired_licenses

MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
CANDIDATE_DSNS = [
    os.environ.get("LICENCE_SWEEP_PG_DSN", ""),
    "postgresql:///postgres",
    "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
]
TODAY = date(2026, 8, 6)
LAPSED_VENDOR = "00000000-0000-0000-0000-00000000a001"
VALID_VENDOR = "00000000-0000-0000-0000-00000000a002"
OTHER_STATUS_VENDOR = "00000000-0000-0000-0000-00000000a003"
ACTOR = "00000000-0000-0000-0000-000000000001"


def _run_psql(args: list[str]) -> tuple[bool, str, str]:
    # No psql on the machine counts as "no reachable database" (skip, or fail when the
    # database is required), not as a crash.
    try:
        p = subprocess.run(args, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return False, "", "psql executable not found"
    return p.returncode == 0, p.stdout.strip(), p.stderr.strip()


def _psql(dsn: str, sql: str) -> tuple[bool, str, str]:
    return _run_psql(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql])


def _psql_file(dsn: str, path: Path) -> tuple[bool, str, str]:
    return _run_psql(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-At", "-f", str(path)])


def _admin_dsn() -> str | None:
    for dsn in CANDIDATE_DSNS:
        if dsn and _psql(dsn, "select 1")[0]:
            return dsn
    return None


def _snapshot(dsn: str) -> str:
    """Every row of every table the sweep could touch, as one comparable string."""
    ok, out, err = _psql(
        dsn,
        "select 'v', id, status, display_name, updated_at from public.vendors order by id; "
        "select 'l', id, vendor_id, status, updated_at from public.vendor_listings order by id; "
        "select 'a', id, action, entity_id from public.audit_log order by id; "
        "select 'c', id, status, expires_on from public.vendor_licences order by id;",
    )
    assert ok, err
    return out


@pytest.fixture(scope="module")
def db() -> Generator[str, None, None]:
    admin = _admin_dsn()
    if admin is None:
        if os.environ.get("LICENCE_SWEEP_PG_REQUIRED") == "1":
            pytest.fail("LICENCE_SWEEP_PG_REQUIRED=1 but no Postgres is reachable")
        pytest.skip("no reachable Postgres")
    name = f"lic_{uuid.uuid4().hex[:10]}"
    assert _psql(admin, f"create database {name}")[0]
    base, _, _ = admin.rpartition("/")
    dsn = f"{base}/{name}"
    previous = os.environ.get("SUPABASE_DB_URL")
    try:
        setup = (
            "do $$ begin "
            "if not exists (select 1 from pg_roles where rolname='service_role') "
            "then create role service_role nosuperuser bypassrls; end if; "
            "if not exists (select 1 from pg_roles where rolname='authenticated') "
            "then create role authenticated nosuperuser; end if; "
            "if not exists (select 1 from pg_roles where rolname='anon') "
            "then create role anon nosuperuser; end if; end $$;"
            "create schema if not exists auth;"
            "create table auth.users (id uuid primary key);"
            "create function auth.uid() returns uuid language sql as $f$ select null::uuid $f$;"
            "create function auth.jwt() returns jsonb language sql as $f$ select '{}'::jsonb $f$;"
            "create function public.has_role(r text) returns boolean language sql "
            "as $f$ select false $f$;"
            "create function public.set_updated_at() returns trigger language plpgsql "
            "as $f$ begin new.updated_at = now(); return new; end $f$;"
            "create table public.vendors (id uuid primary key, status text not null,"
            " owner_user_id uuid,"
            " display_name text, updated_at timestamptz not null default now());"
            "create table public.vendor_listings (id uuid primary key default gen_random_uuid(),"
            " vendor_id uuid not null references public.vendors (id), status text not null,"
            " updated_at timestamptz not null default now());"
            "create table public.audit_log (id uuid primary key default gen_random_uuid(),"
            " actor uuid, action text not null, entity_type text not null, entity_id uuid,"
            " before jsonb, after jsonb);"
            "grant usage on schema public, auth to service_role;"
        )
        ok, _, err = _psql(dsn, setup)
        assert ok, err
        for migration in ("0084_vendor_licences.sql", "0093_license_expiry_enforcement.sql"):
            ok, _, err = _psql_file(dsn, MIGRATIONS / migration)
            assert ok, f"{migration}: {err}"
        ok, _, err = _psql(dsn, "grant all on all tables in schema public to service_role;")
        assert ok, err
        seed = (
            "insert into public.vendors (id, status, display_name) values "
            f"('{LAPSED_VENDOR}', 'active', 'Lapsed | Pharmacy'),"
            f" ('{VALID_VENDOR}', 'active', 'Valid Shop'),"
            f" ('{OTHER_STATUS_VENDOR}', 'suspended', 'Already Suspended');"
            "insert into public.vendor_listings (vendor_id, status) values "
            f"('{LAPSED_VENDOR}', 'active'), ('{LAPSED_VENDOR}', 'paused'),"
            f" ('{LAPSED_VENDOR}', 'removed'), ('{VALID_VENDOR}', 'active'),"
            f" ('{OTHER_STATUS_VENDOR}', 'active');"
            "insert into public.vendor_licences (vendor_id, regulated_class, regulator,"
            " licence_number, expires_on, status) values "
            f"('{LAPSED_VENDOR}', 'pharmacy', 'HPCZ', 'T-1', '2026-08-05', 'verified'),"
            f" ('{VALID_VENDOR}', 'pharmacy', 'HPCZ', 'T-2', '2026-12-31', 'verified'),"
            f" ('{OTHER_STATUS_VENDOR}', 'pharmacy', 'HPCZ', 'T-3', '2026-08-01', 'verified');"
        )
        ok, _, err = _psql(dsn, seed)
        assert ok, err
        os.environ["SUPABASE_DB_URL"] = dsn
        reset_pools()
        yield dsn
    finally:
        reset_pools()
        if previous is None:
            os.environ.pop("SUPABASE_DB_URL", None)
        else:
            os.environ["SUPABASE_DB_URL"] = previous
        _psql(admin, f"drop database if exists {name} with (force)")


def test_1_default_run_is_a_dry_run_and_changes_no_rows(db: str) -> None:
    before = _snapshot(db)

    result = sweep_expired_licenses(object(), today=TODAY)  # type: ignore[arg-type]

    assert _snapshot(db) == before
    assert result.dry_run is True
    assert result.vendors_suspended == 0
    assert result.listings_removed == 0
    assert result.audit_rows == 0
    assert [
        (item.vendor_id, item.shop_name, item.listings_to_remove) for item in result.would_suspend
    ] == [(LAPSED_VENDOR, "Lapsed | Pharmacy", 2)]


def test_2_explicit_dry_run_also_changes_no_rows(db: str) -> None:
    before = _snapshot(db)
    result = sweep_expired_licenses(object(), today=TODAY, dry_run=True)  # type: ignore[arg-type]
    assert _snapshot(db) == before
    assert len(result.would_suspend) == 1


def test_3_real_run_suspends_only_the_lapsed_shop(db: str) -> None:
    result = sweep_expired_licenses(object(), today=TODAY, dry_run=False)  # type: ignore[arg-type]

    assert result.dry_run is False
    assert result.vendors_suspended == 1
    assert result.listings_removed == 2
    assert result.audit_rows == 1
    assert result.would_suspend == ()
    ok, out, err = _psql(
        db,
        "select id, status from public.vendors order by id;",
    )
    assert ok, err
    assert out.splitlines() == [
        f"{LAPSED_VENDOR}|suspended_compliance",
        f"{VALID_VENDOR}|active",
        f"{OTHER_STATUS_VENDOR}|suspended",
    ]
    ok, out, err = _psql(
        db,
        "select vendor_id, status, count(*) from public.vendor_listings "
        "group by vendor_id, status order by vendor_id, status;",
    )
    assert ok, err
    assert out.splitlines() == [
        f"{LAPSED_VENDOR}|removed|3",
        f"{VALID_VENDOR}|active|1",
        f"{OTHER_STATUS_VENDOR}|active|1",
    ]
    ok, out, err = _psql(db, "select count(*) from public.audit_log;")
    assert ok and out == "1", err


def test_4_second_real_run_and_a_dry_run_after_it_change_nothing(db: str) -> None:
    before = _snapshot(db)
    again = sweep_expired_licenses(object(), today=TODAY, dry_run=False)  # type: ignore[arg-type]
    after_dry = sweep_expired_licenses(object(), today=TODAY)  # type: ignore[arg-type]
    assert again.vendors_suspended == 0
    assert after_dry.would_suspend == ()
    assert _snapshot(db) == before
