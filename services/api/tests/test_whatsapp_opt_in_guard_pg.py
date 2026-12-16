# ruff: noqa: E501
"""Real-Postgres tests for the WhatsApp opt-in timestamp migration (20261212000000).

Builds a scratch database with minimal ``profiles`` / ``feature_flags`` / ``auth.jwt()`` /
``has_role()`` stubs, applies the migration and then acts as a plain owner, as the service role
and as a superuser to prove ``guard_profile_owner_update()``:

* rejects an owner writing ``whatsapp_opt_in_at`` (consent evidence cannot be forged),
* still allows the service role (the API) and the superuser,
* still blocks the older id / deleted_at / phone guards and still allows normal owner edits,
* and that the flag is seeded OFF and a re-run never flips it.

DSN: ``WHATSAPP_OPT_IN_PG_DSN`` (a superuser DSN; a scratch database is created and dropped),
else the local socket / the Supabase local stack default. CI sets
``WHATSAPP_OPT_IN_PG_REQUIRED=1`` so a missing database fails instead of skipping.
"""

from __future__ import annotations

import os
import subprocess
import uuid
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

import pytest

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261212000000_whatsapp_opt_in_timestamp.sql"
)
CANDIDATE_DSNS = [
    os.environ.get("WHATSAPP_OPT_IN_PG_DSN", ""),
    "postgresql:///postgres",
    "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
]
USER = "00000000-0000-0000-0000-0000000000a1"
OTHER_USER = "00000000-0000-0000-0000-0000000000a2"
OPT_IN = "2026-12-12 08:00:00+00"
OWNER_ROLE = "wa_owner"

AS_OWNER = (
    f"set session authorization {OWNER_ROLE}; "
    "select set_config('request.jwt.claims', '{\"role\":\"authenticated\"}', false); "
)
AS_SERVICE = (
    f"set session authorization {OWNER_ROLE}; "
    "select set_config('request.jwt.claims', '{\"role\":\"service_role\"}', false); "
)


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


def _apply_migration(dsn: str) -> None:
    proc = subprocess.run(
        ["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(MIGRATION)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.fixture(scope="module")
def db() -> Generator[str, None, None]:
    admin = _admin_dsn()
    if admin is None:
        if os.environ.get("WHATSAPP_OPT_IN_PG_REQUIRED") == "1":
            pytest.fail("WHATSAPP_OPT_IN_PG_REQUIRED=1 but no Postgres is reachable")
        pytest.skip("no reachable Postgres")
    name = f"wao_{uuid.uuid4().hex[:10]}"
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
            "then create role authenticated; end if; "
            f"if not exists (select 1 from pg_roles where rolname='{OWNER_ROLE}') "
            f"then create role {OWNER_ROLE} nosuperuser nobypassrls; end if; end $$;"
            "create schema if not exists auth;"
            "create or replace function auth.jwt() returns jsonb language sql stable as $$ "
            "select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb $$;"
            "create function public.has_role(r text) returns boolean language sql stable as "
            "$$ select false $$;"
            "create table public.profiles (id uuid primary key, phone text,"
            " deleted_at timestamptz, notif_prefs jsonb not null default '{}');"
            "create table public.feature_flags (flag text primary key, enabled boolean not null"
            " default false, description text);"
            f"grant usage on schema public, auth to {OWNER_ROLE};"
            f"grant select, update on public.profiles to {OWNER_ROLE};"
            f"grant execute on function auth.jwt() to {OWNER_ROLE};"
            f"grant execute on function public.has_role(text) to {OWNER_ROLE};"
        )
        assert _psql(dsn, setup).ok
        _apply_migration(dsn)
        trigger = (
            "create trigger profiles_guard_owner_update before update on public.profiles "
            "for each row execute function public.guard_profile_owner_update();"
        )
        assert _psql(dsn, trigger).ok
        yield dsn
    finally:
        _psql(admin, f"drop database if exists {name} with (force)")
        _psql(admin, f"drop role if exists {OWNER_ROLE}")


@pytest.fixture(autouse=True)
def _clean(db: str) -> None:
    sql = (
        "delete from public.profiles; "
        f"insert into public.profiles(id, phone) values ('{USER}', '+260971111111'), "
        f"('{OTHER_USER}', '+260972222222');"
    )
    assert _psql(db, sql).ok


def _opt_in_at(db: str, user: str = USER) -> str:
    out = _psql(
        db, f"select coalesce(whatsapp_opt_in_at::text, 'NULL') from profiles where id='{user}'"
    )
    assert out.ok, out.err
    return out.out


def test_owner_cannot_forge_opt_in_timestamp(db: str) -> None:
    result = _psql(
        db,
        AS_OWNER
        + f"update public.profiles set whatsapp_opt_in_at = '{OPT_IN}' where id = '{USER}';",
    )
    assert not result.ok
    assert "whatsapp_opt_in_at is server-controlled" in result.err
    assert _opt_in_at(db) == "NULL"


def test_owner_cannot_clear_or_backdate_an_existing_opt_in(db: str) -> None:
    assert _psql(
        db, f"update public.profiles set whatsapp_opt_in_at = '{OPT_IN}' where id = '{USER}'"
    ).ok
    for new_value in ("null", "'2020-01-01 00:00:00+00'"):
        result = _psql(
            db,
            AS_OWNER
            + f"update public.profiles set whatsapp_opt_in_at = {new_value} where id = '{USER}';",
        )
        assert not result.ok, new_value
    assert _opt_in_at(db).startswith("2026-12-12")


def test_owner_can_still_edit_other_columns_and_resave_same_opt_in(db: str) -> None:
    assert _psql(
        db, f"update public.profiles set whatsapp_opt_in_at = '{OPT_IN}' where id = '{USER}'"
    ).ok
    result = _psql(
        db,
        AS_OWNER
        + "update public.profiles set notif_prefs = '{\"sms\": true}' where id = '"
        + USER
        + "';",
    )
    assert result.ok, result.err
    assert _opt_in_at(db).startswith("2026-12-12")


def test_service_role_can_set_and_clear_opt_in(db: str) -> None:
    set_it = _psql(
        db,
        AS_SERVICE
        + f"update public.profiles set whatsapp_opt_in_at = '{OPT_IN}' where id = '{USER}';",
    )
    assert set_it.ok, set_it.err
    assert _opt_in_at(db).startswith("2026-12-12")
    clear_it = _psql(
        db,
        AS_SERVICE + f"update public.profiles set whatsapp_opt_in_at = null where id = '{USER}';",
    )
    assert clear_it.ok, clear_it.err
    assert _opt_in_at(db) == "NULL"


def test_superuser_session_is_still_allowed(db: str) -> None:
    result = _psql(
        db, f"update public.profiles set whatsapp_opt_in_at = '{OPT_IN}' where id = '{USER}'"
    )
    assert result.ok, result.err


def test_older_guards_are_intact_for_owners(db: str) -> None:
    cases = {
        "id": f"update public.profiles set id = '{OTHER_USER[:-1]}9' where id = '{USER}';",
        "deleted_at": f"update public.profiles set deleted_at = now() where id = '{USER}';",
        "phone": f"update public.profiles set phone = '+260973333333' where id = '{USER}';",
    }
    for column, sql in cases.items():
        result = _psql(db, AS_OWNER + sql)
        assert not result.ok, column
        assert "server-controlled" in result.err, (column, result.err)


def test_older_guards_do_not_block_the_service_role(db: str) -> None:
    result = _psql(
        db,
        AS_SERVICE + f"update public.profiles set phone = '+260973333333' where id = '{USER}';",
    )
    assert result.ok, result.err


def test_flag_is_seeded_off_and_reapplying_never_flips_it(db: str) -> None:
    flag = "select enabled from public.feature_flags where flag = 'whatsapp_opt_in_required'"
    first = _psql(db, flag)
    assert first.ok and first.out == "f"
    assert _psql(
        db, "update public.feature_flags set enabled = true where flag = 'whatsapp_opt_in_required'"
    ).ok
    _apply_migration(db)
    again = _psql(db, flag)
    assert again.ok and again.out == "t"
    assert _psql(
        db,
        "update public.feature_flags set enabled = false where flag = 'whatsapp_opt_in_required'",
    ).ok
