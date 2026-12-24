"""Real-Postgres tests for the qa_flags table (20261223221000, issue #1526).

Builds a scratch database with minimal ``auth.users`` and the Supabase roles, applies the
migration, then proves:

* the same person flagging the same item twice is rejected by the primary key (one row),
* two different people each get a row (so two flags count),
* the same person may flag a different item,
* ``anon`` and ``authenticated`` can neither read nor change anyone's flags (RLS forced and
  grants revoked); the service role (the API) can read and insert,
* deleting the person's account removes their flags.

DSN: ``QA_FLAGS_PG_DSN`` (a superuser DSN; a scratch database is created and dropped), else the
local socket / the Supabase local stack default. CI may set ``QA_FLAGS_PG_REQUIRED=1`` so a
missing database fails instead of skipping.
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
    / "20261223221000_qa_flags_one_per_user.sql"
)
CANDIDATE_DSNS = [
    os.environ.get("QA_FLAGS_PG_DSN", ""),
    "postgresql:///postgres",
    "postgresql://postgres:postgres@127.0.0.1:54322/postgres",
]
ALICE = "00000000-0000-0000-0000-0000000000a1"
BOB = "00000000-0000-0000-0000-0000000000a2"
CAROL = "00000000-0000-0000-0000-0000000000a3"
DAVE = "00000000-0000-0000-0000-0000000000a4"
Q1 = "00000000-0000-0000-0000-00000000c001"
Q2 = "00000000-0000-0000-0000-00000000c002"
MISSING = "00000000-0000-0000-0000-00000000c999"
ITEM = "00000000-0000-0000-0000-00000000f001"
OTHER_ITEM = "00000000-0000-0000-0000-00000000f002"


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


def _as(role: str, sql: str) -> str:
    return f"set session authorization {role}; {sql}"


def _flag(who: str, item: str = ITEM, kind: str = "questions") -> str:
    return (
        "insert into public.qa_flags (kind, item_id, user_id) "
        f"values ('{kind}', '{item}', '{who}');"
    )


@pytest.fixture(scope="module")
def db() -> Generator[str, None, None]:
    admin = _admin_dsn()
    if admin is None:
        if os.environ.get("QA_FLAGS_PG_REQUIRED") == "1":
            pytest.fail("QA_FLAGS_PG_REQUIRED=1 but no Postgres is reachable")
        pytest.skip("no reachable Postgres")
    name = f"qaf_{uuid.uuid4().hex[:10]}"
    assert _psql(admin, f"create database {name}").ok
    base, _, _ = admin.rpartition("/")
    dsn = f"{base}/{name}"
    try:
        setup = (
            "do $$ declare r text; begin "
            "foreach r in array array['anon','authenticated'] loop "
            "if not exists (select 1 from pg_roles where rolname=r) "
            "then execute format('create role %I nosuperuser nobypassrls', r); end if; "
            "end loop; "
            # As on Supabase, service_role bypasses RLS (even forced RLS); it is not a superuser.
            "if not exists (select 1 from pg_roles where rolname='service_role') "
            "then create role service_role nosuperuser bypassrls; end if; "
            "alter role service_role bypassrls; end $$;"
            "create schema if not exists auth;"
            "create table auth.users (id uuid primary key);"
            f"insert into auth.users values ('{ALICE}'), ('{BOB}'), ('{CAROL}'), ('{DAVE}');"
            "create table public.product_questions (id uuid primary key,"
            " flag_count integer not null default 0, status text not null default 'published');"
            "create table public.product_answers (id uuid primary key,"
            " flag_count integer not null default 0, status text not null default 'published');"
            f"insert into public.product_questions (id) values ('{Q1}'), ('{Q2}');"
            "grant usage on schema public, auth to anon, authenticated, service_role;"
        )
        assert _psql(dsn, setup).ok
        applied = _psql(dsn, MIGRATION.read_text())
        assert applied.ok, applied.err
        yield dsn
    finally:
        _psql(admin, f"drop database if exists {name} with (force)")


def test_migration_is_idempotent(db: str) -> None:
    assert _psql(db, MIGRATION.read_text()).ok


def test_one_person_flagging_twice_is_one_row_two_people_are_two(db: str) -> None:
    service = "service_role"
    assert _psql(db, _as(service, _flag(ALICE))).ok
    repeat = _psql(db, _as(service, _flag(ALICE)))
    assert not repeat.ok and "duplicate key" in repeat.err
    assert _psql(db, _as(service, _flag(BOB))).ok
    count = _psql(
        db, f"select count(*) from public.qa_flags where kind='questions' and item_id='{ITEM}'"
    )
    assert count.out == "2"


def test_same_person_may_flag_another_item_and_kind(db: str) -> None:
    assert _psql(db, _as("service_role", _flag(ALICE, OTHER_ITEM))).ok
    assert _psql(db, _as("service_role", _flag(ALICE, ITEM, kind="answers"))).ok


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_clients_cannot_read_or_change_flags(db: str, role: str) -> None:
    for sql in (
        "select * from public.qa_flags;",
        _flag(BOB, "00000000-0000-0000-0000-00000000f009"),
        "delete from public.qa_flags;",
        "update public.qa_flags set user_id = user_id;",
    ):
        result = _psql(db, _as(role, sql))
        assert not result.ok and "permission denied" in result.err
    assert _psql(db, "select count(*) from public.qa_flags").out != "0"


def test_service_role_can_read_but_not_delete(db: str) -> None:
    read = _psql(db, _as("service_role", "select count(*) from public.qa_flags;"))
    assert read.ok and int(read.out.splitlines()[-1]) >= 2
    deleted = _psql(db, _as("service_role", "delete from public.qa_flags;"))
    assert not deleted.ok and "permission denied" in deleted.err


def test_deleting_the_account_removes_their_flags(db: str) -> None:
    assert _psql(db, f"delete from auth.users where id='{BOB}'").ok
    left = _psql(db, f"select count(*) from public.qa_flags where user_id='{BOB}'")
    assert left.out == "0"


def _rpc(who: str, item: str, hide_at: int = 3, kind: str = "questions") -> str:
    return f"select public.flag_qa_item('{kind}', '{item}', '{who}', {hide_at});"


def _state(db: str, item: str) -> str:
    return _psql(
        db, f"select flag_count || ',' || status from public.product_questions where id='{item}'"
    ).out


def test_function_counts_one_person_once_and_hides_at_the_limit(db: str) -> None:
    def run(who: str) -> str:
        return _psql(db, _as("service_role", _rpc(who, Q1))).out.splitlines()[-1]

    assert run(ALICE) == "t"
    assert run(ALICE) == "f"  # a repeat from the same person changes nothing
    assert _state(db, Q1) == "1,published"
    assert run(DAVE) == "t"
    assert _state(db, Q1) == "2,published"
    assert run(CAROL) == "t"
    assert _state(db, Q1) == "3,hidden"


def test_a_failed_count_rolls_the_flag_back(db: str) -> None:
    before = _psql(db, "select count(*) from public.qa_flags").out
    failed = _psql(db, _as("service_role", _rpc(ALICE, MISSING)))
    assert not failed.ok and "not found" in failed.err
    # The row for the missing item was not left behind, so a retry can still count.
    assert _psql(db, "select count(*) from public.qa_flags").out == before
    assert _psql(db, f"select count(*) from public.qa_flags where item_id='{MISSING}'").out == "0"


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_clients_cannot_call_the_function(db: str, role: str) -> None:
    result = _psql(db, _as(role, _rpc(ALICE, Q2)))
    assert not result.ok and "permission denied" in result.err
