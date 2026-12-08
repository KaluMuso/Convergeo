"""Browser roles hold no write privileges on user_roles, audit_log and config_audit.

#1196. Before migration 20261206040000_revoke_client_writes_audit_and_roles.sql the
roles anon and authenticated held ALL privileges on these tables; only forced RLS with
no write policy kept them out. This suite fails on that earlier schema.
"""

from __future__ import annotations

import pytest
from tests.rls.conftest import PgConn, RoleSession

TABLES: tuple[str, ...] = ("user_roles", "audit_log", "config_audit")
NON_READ_PRIVILEGES: tuple[str, ...] = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
)
PERMISSION_DENIED = "42501"


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_browser_roles_hold_no_non_read_privilege(db: PgConn, table: str, role: str) -> None:
    for privilege in NON_READ_PRIVILEGES:
        held = db.run(f"SELECT has_table_privilege('{role}', 'public.{table}', '{privilege}')::int")
        assert held.ok, held.error
        assert held.rows == ["0"], f"{role} still holds {privilege} on {table}"


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO public.{table} DEFAULT VALUES",
        "UPDATE public.{table} SET id = id",
        "DELETE FROM public.{table}",
        "TRUNCATE public.{table}",
    ],
    ids=["insert", "update", "delete", "truncate"],
)
def test_customer_write_is_a_permission_denial(
    as_customer: RoleSession, table: str, statement: str
) -> None:
    result = as_customer.execute(statement.format(table=table))
    assert not result.ok
    assert result.sqlstate == PERMISSION_DENIED, f"{table}: {result.sqlstate} {result.error}"


# service_role's direct grants differ between prod and the CI schema (prod: audit_log has no
# UPDATE by design; the CI replay gives service_role no SELECT on config_audit), so only the
# privileges both have are pinned. The migration cannot touch service_role either way: it
# revokes from anon and authenticated only, and service_role belongs to neither.
SERVICE_ROLE_PRIVILEGES: dict[str, tuple[str, ...]] = {
    "user_roles": ("SELECT", "INSERT", "UPDATE"),
    "audit_log": ("SELECT", "INSERT"),
    "config_audit": (),
}


@pytest.mark.parametrize("table", TABLES)
def test_service_role_keeps_its_access(db: PgConn, table: str) -> None:
    for privilege in SERVICE_ROLE_PRIVILEGES[table]:
        held = db.run(
            f"SELECT has_table_privilege('service_role', 'public.{table}', '{privilege}')::int"
        )
        assert held.ok and held.rows == ["1"], f"service_role lost {privilege} on {table}"


@pytest.mark.parametrize("browser_role", ["anon", "authenticated"])
def test_service_role_does_not_inherit_from_browser_roles(db: PgConn, browser_role: str) -> None:
    member = db.run(f"SELECT pg_has_role('service_role', '{browser_role}', 'MEMBER')::int")
    assert member.ok, member.error
    assert member.rows == ["0"], f"service_role would lose access when {browser_role} is revoked"


def test_admin_can_still_read_config_audit(as_admin: RoleSession) -> None:
    result = as_admin.execute("SELECT count(*)::int FROM public.config_audit")
    assert result.ok, result.error
