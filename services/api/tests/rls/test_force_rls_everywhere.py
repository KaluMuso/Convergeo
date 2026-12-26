"""Every table a migration creates has row security enabled and forced (#1640)."""

from __future__ import annotations

import pytest
from tests.rls.conftest import PgConn

# Schemas that Supabase or an extension owns, not our migrations.
PLATFORM_SCHEMAS = (
    "auth",
    "extensions",
    "graphql",
    "information_schema",
    "net",
    "pgbouncer",
    "realtime",
    "storage",
    "supabase_functions",
    "supabase_migrations",
    "vault",
)
# Changes with the other payment tables. Remove a name here once its table is forced.
PENDING = {
    "public.door_payment_attempts",
    "public.door_payment_exceptions",
    "public.door_payment_sessions",
}
_UNFORCED = f"""
select n.nspname || '.' || c.relname
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where c.relkind in ('r', 'p')
  and n.nspname not like 'pg\\_%'
  and n.nspname not in ({", ".join(f"'{name}'" for name in PLATFORM_SCHEMAS)})
  and not (c.relrowsecurity and c.relforcerowsecurity)
  and not exists (
    select 1 from pg_depend d where d.objid = c.oid and d.deptype = 'e'
  )
order by 1;
"""


def _script(db: PgConn, sql: str) -> list[str]:
    result = db.run_script(f"begin; {sql} rollback;")
    assert result.ok, result.error
    return result.rows


def test_every_table_forces_row_security(db: PgConn) -> None:
    result = db.run(_UNFORCED)
    assert result.ok, result.error
    assert set(result.rows) == PENDING


def test_the_check_notices_a_new_table_without_it(db: PgConn) -> None:
    rows = _script(db, "create table public.force_probe (id int);" + _UNFORCED)
    assert "public.force_probe" in rows


@pytest.mark.parametrize("table", ["public.vendor_plans", "private.rate_counter_scope_manifest"])
def test_an_owner_without_bypass_reads_no_rows(db: PgConn, table: str) -> None:
    schema = table.split(".")[0]
    rows = _script(
        db,
        f"""
        create role force_probe_owner nologin nobypassrls;
        grant usage, create on schema {schema} to force_probe_owner;
        select 'COUNT ' || (count(*) > 0) from {table};
        alter table {table} owner to force_probe_owner;
        set local role force_probe_owner;
        select 'COUNT ' || (count(*) > 0) from {table};
        """,
    )
    assert [row for row in rows if row.startswith("COUNT")] == ["COUNT true", "COUNT false"]


def test_the_rate_limiter_still_reads_its_scope_list(db: PgConn) -> None:
    rows = _script(
        db,
        """
        set local role service_role;
        select 'ALLOWED ' || allowed
        from public.bump_rate_counter('ask_ip', 'force-probe', interval '1 minute', 5);
        """,
    )
    assert "ALLOWED true" in rows
