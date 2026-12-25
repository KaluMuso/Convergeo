# ruff: noqa: E501
"""Real-Postgres tests for the marketing email evidence guard (20261223220000, issue #1971).

Builds a scratch database with minimal ``profiles`` / ``auth.jwt()`` / ``has_role()`` stubs,
applies the migration and acts as a plain owner, the service role and a superuser to prove
``guard_profile_owner_update()``:

* rejects an owner setting, changing or removing ``marketing_email``,
  ``marketing_email_opt_in_at`` or ``marketing_email_opt_in_source`` inside ``notif_prefs``,
* still allows the service role (the API) and the superuser to write them,
* still allows an owner to change other ``notif_prefs`` keys and keeps the earlier id,
  deleted_at, phone, whatsapp_opt_in_at and whatsapp_stop_at guards.

DSN: ``MARKETING_EVIDENCE_PG_DSN`` (a superuser DSN; a scratch database is created and dropped),
else the local socket / the Supabase local stack default. CI sets
``MARKETING_EVIDENCE_PG_REQUIRED=1`` so a missing database fails instead of skipping.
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
    / "20261223220000_lock_marketing_email_evidence.sql"
)
CANDIDATE_DSNS = [
    os.environ.get("MARKETING_EVIDENCE_PG_DSN", ""),
    "postgresql:///postgres",
    "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
]
USER = "00000000-0000-0000-0000-0000000000b1"
OWNER_ROLE = "me_owner"

AS_OWNER = (
    f"set session authorization {OWNER_ROLE}; "
    "select set_config('request.jwt.claims', '{\"role\":\"authenticated\"}', false); "
)
AS_SUPERUSER = "set session authorization postgres; "
AS_SERVICE = (
    f"set session authorization {OWNER_ROLE}; "
    "select set_config('request.jwt.claims', '{\"role\":\"service_role\"}', false); "
)
EVIDENCE = (
    '{"email": true, "marketing_email": true, '
    '"marketing_email_opt_in_at": "2026-12-23T10:00:00+00:00", '
    '"marketing_email_opt_in_source": "account_preferences"}'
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


@pytest.fixture(scope="module")
def db() -> Generator[str, None, None]:
    admin = _admin_dsn()
    if admin is None:
        if os.environ.get("MARKETING_EVIDENCE_PG_REQUIRED") == "1":
            pytest.fail("MARKETING_EVIDENCE_PG_REQUIRED=1 but no Postgres is reachable")
        pytest.skip("no reachable Postgres")
    name = f"mev_{uuid.uuid4().hex[:10]}"
    assert _psql(admin, f"create database {name}").ok
    base, _, _ = admin.rpartition("/")
    dsn = f"{base}/{name}"
    try:
        setup = (
            "do $$ begin "
            f"if not exists (select 1 from pg_roles where rolname='{OWNER_ROLE}') "
            f"then create role {OWNER_ROLE} nosuperuser nobypassrls; end if; end $$;"
            "create schema if not exists auth;"
            "create or replace function auth.jwt() returns jsonb language sql stable as $$ "
            "select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb $$;"
            "create function public.has_role(r text) returns boolean language sql stable as "
            "$$ select false $$;"
            "create table public.profiles (id uuid primary key, phone text,"
            " deleted_at timestamptz, whatsapp_opt_in_at timestamptz, whatsapp_stop_at timestamptz,"
            " notif_prefs jsonb not null default '{}');"
            f"grant usage on schema public, auth to {OWNER_ROLE};"
            f"grant select, update on public.profiles to {OWNER_ROLE};"
            f"grant execute on function auth.jwt() to {OWNER_ROLE};"
            f"grant execute on function public.has_role(text) to {OWNER_ROLE};"
        )
        assert _psql(dsn, setup).ok
        proc = subprocess.run(
            ["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(MIGRATION)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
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
        f"insert into public.profiles(id, phone, notif_prefs) values "
        f"('{USER}', '+260971111111', '{{\"email\": true}}');"
    )
    assert _psql(db, sql).ok


def _prefs(db: str) -> str:
    out = _psql(db, f"select notif_prefs::text from profiles where id='{USER}'")
    assert out.ok, out.err
    return out.out


def _set_as(role_sql: str, prefs_sql: str) -> str:
    return role_sql + f"update public.profiles set notif_prefs = {prefs_sql} where id = '{USER}';"


@pytest.mark.parametrize(
    "forged",
    [
        '\'{"email": true, "marketing_email": true}\'',
        '\'{"email": true, "marketing_email_opt_in_at": "2026-12-23T10:00:00+00:00"}\'',
        '\'{"email": true, "marketing_email_opt_in_source": "account_preferences"}\'',
        f"'{EVIDENCE}'",
    ],
    ids=["flag", "time", "source", "all-three"],
)
def test_owner_cannot_forge_offers_evidence(db: str, forged: str) -> None:
    result = _psql(db, _set_as(AS_OWNER, forged))
    assert not result.ok
    assert "marketing email consent" in result.err
    assert "marketing_email" not in _prefs(db)


def test_owner_cannot_change_or_remove_existing_evidence(db: str) -> None:
    assert _psql(db, _set_as(AS_SUPERUSER, f"'{EVIDENCE}'")).ok  # as superuser, like the API
    for new in (
        "'{\"email\": true}'",  # erase the record
        '\'{"email": true, "marketing_email": false, "marketing_email_opt_in_at": "2026-12-23T10:00:00+00:00", "marketing_email_opt_in_source": "account_preferences"}\'',
        '\'{"email": true, "marketing_email": true, "marketing_email_opt_in_at": "2020-01-01T00:00:00+00:00", "marketing_email_opt_in_source": "account_preferences"}\'',
        '\'{"email": true, "marketing_email": true, "marketing_email_opt_in_at": "2026-12-23T10:00:00+00:00", "marketing_email_opt_in_source": "checkout"}\'',
    ):
        assert not _psql(db, _set_as(AS_OWNER, new)).ok, new
    assert "2026-12-23T10:00:00" in _prefs(db)
    assert '"marketing_email": true' in _prefs(db)


def test_owner_can_still_change_other_notif_prefs_keys(db: str) -> None:
    assert _psql(db, _set_as(AS_SUPERUSER, f"'{EVIDENCE}'")).ok
    keep = EVIDENCE.replace('"email": true', '"email": false')
    result = _psql(db, _set_as(AS_OWNER, f"'{keep}'"))
    assert result.ok, result.err
    assert '"email": false' in _prefs(db)
    assert "account_preferences" in _prefs(db)


def test_service_role_can_write_and_clear_evidence(db: str) -> None:
    assert _psql(db, _set_as(AS_SERVICE, f"'{EVIDENCE}'")).ok
    assert "marketing_email_opt_in_source" in _prefs(db)
    assert _psql(db, _set_as(AS_SERVICE, "'{\"email\": true}'")).ok
    assert "marketing_email" not in _prefs(db)


def test_superuser_can_write_evidence(db: str) -> None:
    assert _psql(db, _set_as(AS_SUPERUSER, f"'{EVIDENCE}'")).ok
    assert "marketing_email_opt_in_at" in _prefs(db)


@pytest.mark.parametrize(
    ("column_set", "message"),
    [
        ("phone = '+260979999999'", "phone is server-controlled"),
        ("whatsapp_opt_in_at = now()", "whatsapp_opt_in_at is server-controlled"),
        ("whatsapp_stop_at = now()", "whatsapp_stop_at is server-controlled"),
        ("deleted_at = now()", "deleted_at are server-controlled"),
    ],
)
def test_earlier_guards_still_apply_to_owner(db: str, column_set: str, message: str) -> None:
    result = _psql(db, AS_OWNER + f"update public.profiles set {column_set} where id = '{USER}';")
    assert not result.ok
    assert message in result.err
