"""Admin open service-requests board: quote totals must not rely on PostgREST row caps."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.routers import admin_boards_service_requests as mod
from app.services.db import SqlResult

JOB_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CREATED = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

# Supabase PostgREST default max_rows; row scans silently stop here.
_POSTGREST_MAX_ROWS = 1_000


def _count_quotes_like_postgrest_row_scan(rows: list[dict[str, str]], job_id: str) -> int:
    """Regression helper: old board logic capped at max_rows per query."""
    capped = rows[:_POSTGREST_MAX_ROWS]
    return sum(1 for row in capped if row.get("job_id") == job_id)


def test_postgrest_row_scan_undercounts_when_job_has_over_max_quotes() -> None:
    rows = [{"job_id": JOB_ID} for _ in range(1_001)]
    assert _count_quotes_like_postgrest_row_scan(rows, JOB_ID) == _POSTGREST_MAX_ROWS


def test_quote_counts_by_job_uses_sql_aggregate(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_sql(script: str) -> SqlResult:
        seen.append(script)
        assert JOB_ID in script
        assert "GROUP BY job_id" in script
        return SqlResult(ok=True, rows=[f"{JOB_ID}|1001"])

    monkeypatch.setattr(mod, "run_sql_script", fake_sql)
    assert mod._quote_counts_by_job([JOB_ID]) == {JOB_ID: 1001}
    assert len(seen) == 1


def test_service_requests_board_attaches_sql_quote_totals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_quote_counts_by_job", lambda job_ids: {JOB_ID: 1001})

    class FakeQuery:
        def __init__(self) -> None:
            self._limit: int | None = None
            self._statuses: list[str] | None = None

        def select(self, _columns: str) -> FakeQuery:
            return self

        def in_(self, column: str, values: list[str]) -> FakeQuery:
            if column == "status":
                self._statuses = values
            return self

        def order(self, _column: str, *, desc: bool = False) -> FakeQuery:
            return self

        def limit(self, count: int) -> FakeQuery:
            self._limit = count
            return self

        def execute(self) -> MagicMock:
            return MagicMock(
                data=[
                    {
                        "id": JOB_ID,
                        "category": "plumbing",
                        "status": "open",
                        "preferred_date": None,
                        "created_at": CREATED.isoformat(),
                    }
                ]
            )

    client = MagicMock()
    client.table.return_value = FakeQuery()

    out = mod.service_requests_board(service_client=MagicMock(client=client))
    assert len(out.items) == 1
    assert out.items[0].quote_count == 1001


def test_quote_counts_by_job_empty_ids_skips_sql() -> None:
    assert mod._quote_counts_by_job([]) == {}