"""The "download my data" column lists match the database."""

from __future__ import annotations

import pytest
from app.services.privacy_export import EXPORT_COLUMNS, NOT_EXPORTED
from tests.rls.conftest import PgConn


@pytest.mark.parametrize("table", sorted(EXPORT_COLUMNS))
def test_every_column_is_exported_or_left_out_on_purpose(db: PgConn, table: str) -> None:
    result = db.run(
        "select column_name from information_schema.columns "
        f"where table_schema = 'public' and table_name = '{table}'"
    )
    assert result.ok, result.error
    exported, left_out = set(EXPORT_COLUMNS[table]), NOT_EXPORTED.get(table, frozenset())
    assert not exported & left_out
    assert set(result.rows) == exported | left_out


@pytest.mark.parametrize("table", sorted(EXPORT_COLUMNS))
def test_a_signed_in_customer_may_read_the_exported_columns(db: PgConn, table: str) -> None:
    result = db.run(
        "select c from unnest(array["
        + ", ".join(f"'{column}'" for column in EXPORT_COLUMNS[table])
        + f"]) c where not has_column_privilege('authenticated', 'public.{table}', c, 'SELECT')"
    )
    assert result.ok, result.error
    assert result.rows == []
