# ruff: noqa: E501
"""Real-Postgres tests for the vendor_commission_overrides migration.

Applies the migration to a scratch database (with minimal vendors / vendor_listings /
platform_config stubs) and exercises the triggers directly: activation on first live listing,
no restart, overlap, pending-vs-fixed, unique index, the founding cap (including a concurrent
race), immutability, and privileges. Skipped when no Postgres is reachable.

DSN: ``VENDOR_OVERRIDE_PG_DSN`` (a superuser DSN; a scratch database is created and dropped),
else the local socket / the Supabase local stack default.
"""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

import pytest

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261211150000_vendor_commission_overrides.sql"
)
CANDIDATE_DSNS = [
    os.environ.get("VENDOR_OVERRIDE_PG_DSN", ""),
    "postgresql:///postgres",
    "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
]
ACTOR = "00000000-0000-0000-0000-0000000000aa"
V = [f"00000000-0000-0000-0000-0000000000{n:02d}" for n in range(1, 6)]


@dataclass
class Out:
    ok: bool
    out: str
    err: str


def _psql(dsn: str, sql: str) -> Out:
    p = subprocess.run(
        ["psql", dsn, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    return Out(p.returncode == 0, p.stdout.strip(), p.stderr.strip())


def _admin_dsn() -> str | None:
    for dsn in CANDIDATE_DSNS:
        if dsn and _psql(dsn, "select 1").ok:
            return dsn
    return None


@pytest.fixture(scope="module")
def db() -> Generator[str, None, None]:
    admin = _admin_dsn()
    if admin is None:
        # CI sets VENDOR_OVERRIDE_PG_REQUIRED=1 on the one job that has a database, so a missing
        # database there fails loudly instead of skipping. Shards without Postgres just skip.
        if os.environ.get("VENDOR_OVERRIDE_PG_REQUIRED") == "1":
            pytest.fail("VENDOR_OVERRIDE_PG_REQUIRED=1 but no Postgres is reachable")
        pytest.skip("no reachable Postgres")
    name = f"vco_{uuid.uuid4().hex[:10]}"
    assert _psql(admin, f"create database {name}").ok
    base, _, _ = admin.rpartition("/")
    dsn = f"{base}/{name}"
    try:
        setup = (
            "do $$ begin "
            "if not exists (select 1 from pg_roles where rolname='service_role') "
            "then create role service_role; end if; "
            "if not exists (select 1 from pg_roles where rolname='anon') then create role anon; end if;"
            "if not exists (select 1 from pg_roles where rolname='authenticated') "
            "then create role authenticated; end if; end $$;"
            "create table public.vendors (id uuid primary key);"
            "create table public.vendor_listings (id uuid primary key default gen_random_uuid(),"
            " vendor_id uuid not null references public.vendors(id), status text not null default 'draft');"
            "create table public.platform_config (key text primary key, value jsonb not null,"
            " description text);"
        )
        assert _psql(dsn, setup).ok
        proc = subprocess.run(
            ["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(MIGRATION)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        vals = ",".join(f"('{v}')" for v in V)
        assert _psql(dsn, f"insert into public.vendors(id) values {vals}").ok
        role = f"vco_pub_{name[4:]}"
        # A plain (non-superuser, non-owner) role that can publish listings but has no grant on
        # the overrides table: proves the SECURITY DEFINER activation on a FORCE-RLS table.
        assert _psql(
            dsn,
            f"create role {role} nosuperuser nobypassrls; "
            f"grant usage on schema public to {role}; "
            f"grant select, insert, update on public.vendor_listings to {role}; "
            f"grant select on public.vendors to {role}",
        ).ok
        os.environ["_VCO_PUBLISHER"] = role
        yield dsn
    finally:
        _psql(admin, f"drop database if exists {name} with (force)")
        _psql(admin, f"drop role if exists vco_pub_{name[4:]}")


@pytest.fixture(autouse=True)
def _clean(db: str) -> None:
    assert _psql(
        db,
        "delete from public.vendor_commission_overrides; delete from public.vendor_listings;"
        " update public.platform_config set value='20'::jsonb where key='founding_vendor_cap';",
    ).ok


def _founding(vendor: str, days: int = 60) -> str:
    return (
        "insert into public.vendor_commission_overrides"
        "(vendor_id, anchor, duration_days, reason, created_by) "
        f"values ('{vendor}', 'first_live_listing', {days}, 'founding', '{ACTOR}')"
    )


def _fixed(vendor: str, start: str, end: str) -> str:
    return (
        "insert into public.vendor_commission_overrides"
        "(vendor_id, starts_at, ends_at, reason, created_by) "
        f"values ('{vendor}', {start}, {end}, 'fixed', '{ACTOR}')"
    )


def _row(db: str, vendor: str, col: str) -> str:
    return _psql(
        db, f"select {col} from public.vendor_commission_overrides where vendor_id='{vendor}'"
    ).out


def test_cap_default_is_seeded(db: str) -> None:
    assert (
        _psql(db, "select value from public.platform_config where key='founding_vendor_cap'").out
        == "20"
    )


def test_activation_on_first_live_listing_and_no_restart(db: str) -> None:
    assert _psql(db, _founding(V[0])).ok
    assert _row(db, V[0], "starts_at is null") == "t"
    assert _psql(db, f"insert into public.vendor_listings(vendor_id) values ('{V[0]}')").ok
    assert _row(db, V[0], "starts_at is null") == "t", "a draft listing must not start the window"
    assert _psql(db, "update public.vendor_listings set status='active'").ok
    assert _row(db, V[0], "ends_at - starts_at = interval '60 days'") == "t"
    started = _row(db, V[0], "starts_at::text")
    # Pause then go live again (re-live) and add a second live listing: never restarts.
    assert _psql(db, "update public.vendor_listings set status='paused'").ok
    time.sleep(0.05)
    assert _psql(db, "update public.vendor_listings set status='active'").ok
    assert _psql(
        db, f"insert into public.vendor_listings(vendor_id,status) values ('{V[0]}','active')"
    ).ok
    assert _row(db, V[0], "starts_at::text") == started


def test_already_live_vendor_starts_at_creation(db: str) -> None:
    assert _psql(
        db, f"insert into public.vendor_listings(vendor_id,status) values ('{V[1]}','active')"
    ).ok
    assert _psql(db, _founding(V[1])).ok
    assert (
        _row(db, V[1], "starts_at is not null and ends_at - starts_at = interval '60 days'") == "t"
    )


def test_other_vendors_listing_does_not_activate(db: str) -> None:
    assert _psql(db, _founding(V[0])).ok
    assert _psql(
        db, f"insert into public.vendor_listings(vendor_id,status) values ('{V[1]}','active')"
    ).ok
    assert _row(db, V[0], "starts_at is null") == "t"


def test_revoked_pending_row_never_activates(db: str) -> None:
    assert _psql(db, _founding(V[0])).ok
    assert _psql(
        db,
        f"update public.vendor_commission_overrides set revoked_at=now(), revoked_by='{ACTOR}'",
    ).ok
    assert _psql(
        db, f"insert into public.vendor_listings(vendor_id,status) values ('{V[0]}','active')"
    ).ok
    assert _row(db, V[0], "starts_at is null") == "t"


def test_fixed_window_over_pending_founding_row_is_rejected_and_publish_still_works(
    db: str,
) -> None:
    assert _psql(db, _founding(V[0])).ok
    res = _psql(db, _fixed(V[0], "now()", "now() + interval '5 days'"))
    assert not res.ok and "overlaps" in res.err
    # The vendor can still publish; the founding window activates cleanly.
    assert _psql(
        db, f"insert into public.vendor_listings(vendor_id,status) values ('{V[0]}','active')"
    ).ok
    assert _row(db, V[0], "starts_at is not null") == "t"


def test_founding_row_rejected_while_another_window_is_upcoming(db: str) -> None:
    assert _psql(db, _fixed(V[0], "now() + interval '10 days'", "now() + interval '20 days'")).ok
    res = _psql(db, _founding(V[0]))
    assert not res.ok and "overlaps" in res.err


def test_dated_overlap_rejected_adjacent_allowed(db: str) -> None:
    assert _psql(db, _fixed(V[0], "now()", "now() + interval '10 days'")).ok
    assert not _psql(db, _fixed(V[0], "now() + interval '5 days'", "now() + interval '15 days'")).ok
    assert _psql(db, _fixed(V[0], "now() + interval '10 days'", "now() + interval '15 days'")).ok
    assert _psql(db, _fixed(V[1], "now()", "now() + interval '10 days'")).ok  # other vendor


def test_second_founding_row_for_a_vendor_is_rejected(db: str) -> None:
    assert _psql(db, _founding(V[0])).ok
    assert not _psql(db, _founding(V[0])).ok
    # After revoking, a new founding row is allowed again (unique index is partial).
    assert _psql(
        db, f"update public.vendor_commission_overrides set revoked_at=now(), revoked_by='{ACTOR}'"
    ).ok
    assert _psql(db, _founding(V[0])).ok


def test_unique_index_exists_and_is_partial(db: str) -> None:
    out = _psql(
        db,
        "select indexdef from pg_indexes where indexname='vendor_commission_overrides_one_first_live'",
    ).out
    assert "UNIQUE" in out and "revoked_at IS NULL" in out


def test_fixed_window_longer_than_366_days_rejected(db: str) -> None:
    assert not _psql(db, _fixed(V[0], "now()", "now() + interval '400 days'")).ok
    assert _psql(db, _fixed(V[0], "now()", "now() + interval '366 days'")).ok


def test_founding_cap_enforced_and_revoke_frees_a_slot(db: str) -> None:
    assert _psql(
        db, "update public.platform_config set value='2'::jsonb where key='founding_vendor_cap'"
    ).ok
    assert _psql(db, _founding(V[0])).ok
    assert _psql(db, _founding(V[1])).ok
    res = _psql(db, _founding(V[2]))
    assert not res.ok and "founding vendor cap reached" in res.err
    # Fixed windows do not count towards the cap.
    assert _psql(db, _fixed(V[3], "now()", "now() + interval '5 days'")).ok
    assert _psql(
        db,
        "update public.vendor_commission_overrides set revoked_at=now(), revoked_by="
        f"'{ACTOR}' where vendor_id='{V[0]}'",
    ).ok
    assert _psql(db, _founding(V[2])).ok


def test_founding_cap_holds_under_concurrent_creates(db: str) -> None:
    assert _psql(
        db, "update public.platform_config set value='1'::jsonb where key='founding_vendor_cap'"
    ).ok
    slow = f"begin; {_founding(V[0])}; select pg_sleep(1.5); commit;"
    first = subprocess.Popen(
        ["psql", db, "-v", "ON_ERROR_STOP=1", "-At", "-c", slow],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.5)
    second = _psql(db, _founding(V[1]))
    _out, _err = first.communicate()
    assert first.returncode == 0
    assert not second.ok and "founding vendor cap reached" in second.err
    assert _psql(db, "select count(*) from public.vendor_commission_overrides").out == "1"


@pytest.mark.parametrize(
    "assignment",
    [
        "rate_bps = 500",
        "reason = 'changed'",
        f"vendor_id = '{V[4]}'",
        "duration_days = 30",
        "anchor = 'first_live_listing'",
        "ends_at = ends_at + interval '30 days'",
        "starts_at = starts_at - interval '1 day'",
    ],
)
def test_rows_are_immutable(db: str, assignment: str) -> None:
    assert _psql(db, _fixed(V[0], "now()", "now() + interval '10 days'")).ok
    assert not _psql(db, f"update public.vendor_commission_overrides set {assignment}").ok


def test_pending_row_cannot_be_given_arbitrary_dates(db: str) -> None:
    assert _psql(db, _founding(V[0])).ok
    res = _psql(
        db,
        "update public.vendor_commission_overrides set starts_at=now(), ends_at=now()+interval '999 days'",
    )
    assert not res.ok


def test_revoked_row_cannot_be_changed_or_unrevoked(db: str) -> None:
    assert _psql(db, _fixed(V[0], "now()", "now() + interval '10 days'")).ok
    assert _psql(
        db, f"update public.vendor_commission_overrides set revoked_at=now(), revoked_by='{ACTOR}'"
    ).ok
    assert not _psql(
        db, "update public.vendor_commission_overrides set revoked_at=null, revoked_by=null"
    ).ok


def test_client_roles_have_no_access(db: str) -> None:
    for role in ("anon", "authenticated"):
        assert (
            _psql(
                db,
                f"select has_table_privilege('{role}', 'public.vendor_commission_overrides', 'select')",
            ).out
            == "f"
        )
        for fn in (
            "vendor_commission_override_activate_on_live",
            "vendor_commission_overrides_reject_overlap",
            "vendor_commission_overrides_guard_immutable",
        ):
            assert (
                _psql(
                    db, f"select has_function_privilege('{role}', 'public.{fn}()', 'execute')"
                ).out
                == "f"
            )
    assert (
        _psql(
            db,
            "select relrowsecurity and relforcerowsecurity from pg_class where relname='vendor_commission_overrides'",
        ).out
        == "t"
    )


def test_functions_have_pinned_search_path_and_definer_flags(db: str) -> None:
    rows = _psql(
        db,
        "select proname || '|' || prosecdef || '|' || coalesce(proconfig::text, '') "
        "from pg_proc where pronamespace = 'public'::regnamespace "
        "and proname like 'vendor_commission_override%' order by proname",
    ).out.splitlines()
    by_name = {r.split("|")[0]: r.split("|")[1:] for r in rows}
    assert set(by_name) == {
        "vendor_commission_override_activate_on_live",
        "vendor_commission_overrides_guard_immutable",
        "vendor_commission_overrides_reject_overlap",
    }
    for name, (secdef, config) in by_name.items():
        assert 'search_path=""' in config.replace("\\", ""), (name, config)
        expected = "true" if name == "vendor_commission_override_activate_on_live" else "false"
        assert secdef == expected, (name, secdef)


def test_security_definer_activation_works_for_a_role_without_table_access(db: str) -> None:
    role = os.environ["_VCO_PUBLISHER"]
    assert _psql(db, _founding(V[0])).ok
    # The publishing role cannot read or write the overrides table directly ...
    assert not _psql(db, f"set role {role}; select * from public.vendor_commission_overrides").ok
    # ... yet publishing a listing as that role starts the window (definer update, FORCE RLS).
    res = _psql(
        db,
        f"set role {role}; insert into public.vendor_listings(vendor_id,status) "
        f"values ('{V[0]}','active')",
    )
    assert res.ok, res.err
    assert _row(db, V[0], "ends_at - starts_at = interval '60 days'") == "t"


@pytest.mark.parametrize(
    ("json_value", "second_allowed"),
    [("0", False), ("-5", False), ('"abc"', True), ("null", True)],
    ids=["zero", "negative", "garbage", "json-null"],
)
def test_cap_setting_below_one_or_garbage_never_blocks_every_grant(
    db: str, json_value: str, second_allowed: bool
) -> None:
    assert _psql(
        db,
        f"update public.platform_config set value='{json_value}'::jsonb "
        "where key='founding_vendor_cap'",
    ).ok
    # <= 0 clamps to 1 (first grant works, second is refused); garbage falls back to 20.
    assert _psql(db, _founding(V[0])).ok
    assert _psql(db, _founding(V[1])).ok is second_allowed
