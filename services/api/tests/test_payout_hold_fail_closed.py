"""Escrow hold guard: an unreadable collection timestamp must block the payout."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.errors import AppError
from app.services.db import SqlResult
from app.services.payouts import hold as hold_mod

VENDOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


def test_unparseable_timestamp_blocks_payout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        hold_mod, "run_sql_script", lambda _s: SqlResult(ok=True, rows=["not-a-date"])
    )
    with pytest.raises(AppError) as exc:
        hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)
    assert exc.value.http_status == 500
    assert exc.value.code == "ledger_query_failed"


def test_no_unreleased_escrow_still_allows_payout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hold_mod, "run_sql_script", lambda _s: SqlResult(ok=True, rows=[]))
    hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)


@pytest.mark.parametrize(
    "stamp",
    [
        "2020-01-01 00:00:00.123456+00",
        "2020-01-01 00:00:00+02",
        "2020-01-01 00:00:00+00:30",
        "2020-01-01 00:00:00",
        "2020-01-01T00:00:00Z",
    ],
)
def test_valid_old_postgres_timestamps_pass(monkeypatch: pytest.MonkeyPatch, stamp: str) -> None:
    monkeypatch.setattr(hold_mod, "run_sql_script", lambda _s: SqlResult(ok=True, rows=[stamp]))
    hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)


def test_recent_timestamp_gives_409(monkeypatch: pytest.MonkeyPatch) -> None:
    recent = (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S.%f+00")
    monkeypatch.setattr(hold_mod, "run_sql_script", lambda _s: SqlResult(ok=True, rows=[recent]))
    with pytest.raises(AppError) as exc:
        hold_mod.assert_escrow_minimum_hold_elapsed(VENDOR)
    assert exc.value.http_status == 409
    assert exc.value.code == "escrow_hold_not_elapsed"
