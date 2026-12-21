"""#1196: the grants migration revokes every non-read privilege from browser roles.

Postgres-free guard on the migration text, so a cloud run without a database still
catches an edit that weakens it. The live catalogue is covered by
tests/rls/test_audit_roles_client_writes_revoked.py.
"""

from __future__ import annotations

import re
from pathlib import Path

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase"
    / "migrations"
    / "20261206040000_revoke_client_writes_audit_and_roles.sql"
)
TABLES = ("user_roles", "audit_log", "config_audit")
REQUIRED = ("insert", "update", "delete", "truncate", "references", "trigger")


def _statements() -> list[str]:
    sql = "\n".join(
        line
        for line in MIGRATION.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )
    return [s.strip().lower() for s in sql.split(";") if s.strip()]


def test_migration_is_a_single_revoke() -> None:
    statements = _statements()
    assert len(statements) == 1
    assert statements[0].startswith("revoke ")


def test_revokes_every_write_privilege_on_the_three_tables() -> None:
    statement = _statements()[0]
    privileges = statement.split(" on ")[0]
    for privilege in REQUIRED:
        assert re.search(rf"\b{privilege}\b", privileges), f"{privilege} not revoked"
    for table in TABLES:
        assert f"public.{table}" in statement, f"{table} missing"


def test_targets_only_browser_roles_and_keeps_select() -> None:
    statement = _statements()[0]
    grantees = statement.split(" from ")[1]
    assert {r.strip() for r in grantees.split(",")} == {"anon", "authenticated"}
    assert not re.search(r"\bselect\b", statement.split(" on ")[0])
    assert "service_role" not in statement
