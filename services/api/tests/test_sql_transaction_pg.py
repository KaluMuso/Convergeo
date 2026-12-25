"""``sql_transaction``: several scripts commit together or not at all (real Postgres)."""

# ruff: noqa: F811
from __future__ import annotations

from collections.abc import Generator

import pytest
from app.services.db import SqlTransactionError, run_sql_script, sql_transaction
from tests.rls.conftest import PgConn, resolve_db_url


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    conn = PgConn(resolve_db_url())
    if not conn.run("SELECT 1").ok:
        pytest.skip("Postgres not reachable")
    monkeypatch.setenv("SUPABASE_DB_URL", conn.dsn)
    assert run_sql_script("CREATE TABLE IF NOT EXISTS sql_txn_probe (n int);").ok
    yield "sql_txn_probe"
    assert run_sql_script("DROP TABLE sql_txn_probe;").ok


def _insert(table: str, n: int) -> None:
    assert run_sql_script(f"BEGIN;\nINSERT INTO {table} VALUES ({n});\nCOMMIT;").ok


def _rows(table: str) -> list[str]:
    return run_sql_script(f"SELECT n FROM {table} ORDER BY n;").rows


def test_a_scripts_own_commit_does_not_end_the_shared_transaction(table: str) -> None:
    with pytest.raises(RuntimeError), sql_transaction():
        _insert(table, 1)
        assert _rows(table) == ["1"]  # visible inside
        raise RuntimeError("stop")
    assert _rows(table) == []


def test_all_scripts_commit_together(table: str) -> None:
    with sql_transaction():
        _insert(table, 1)
        _insert(table, 2)
    assert _rows(table) == ["1", "2"]


def test_a_failure_the_caller_ignored_still_rolls_everything_back(table: str) -> None:
    with pytest.raises(SqlTransactionError), sql_transaction():
        _insert(table, 1)
        assert not run_sql_script("SELECT 1/0;").ok
        assert not run_sql_script(f"SELECT n FROM {table};").ok  # refused, not run alone
    assert _rows(table) == []


def test_plpgsql_blocks_keep_their_begin(table: str) -> None:
    with sql_transaction():
        assert run_sql_script(f"DO $$\nBEGIN\n  INSERT INTO {table} VALUES (3);\nEND\n$$;").ok
    assert _rows(table) == ["3"]


def test_an_error_at_commit_is_reported_and_nothing_is_kept(table: str) -> None:
    assert run_sql_script(
        f"ALTER TABLE {table} ADD CONSTRAINT one UNIQUE (n) DEFERRABLE INITIALLY DEFERRED;"
    ).ok
    with pytest.raises(SqlTransactionError), sql_transaction():
        _insert(table, 1)
        _insert(table, 1)
    assert _rows(table) == []


def test_it_cannot_be_nested_and_leaves_no_state_behind(table: str) -> None:
    with pytest.raises(SqlTransactionError), sql_transaction():
        with sql_transaction():
            pass
    _insert(table, 9)  # back to one script, one transaction
    assert _rows(table) == ["9"]


def test_an_unreachable_database_is_an_error_not_a_silent_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://postgres:postgres@127.0.0.1:1/none")
    monkeypatch.setenv("SUPABASE_DB_POOL_TIMEOUT", "1")
    with pytest.raises(SqlTransactionError), sql_transaction():
        pytest.fail("the block must not run")
