"""Escrow hold guard: an unreadable collection timestamp must block the payout."""

from __future__ import annotations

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
