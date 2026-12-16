"""Convergeo's own TPIN on receipts: admin setting first, env fallback, never breaks issuing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from app.services.invoicing import issue


def _result(rows: list[str], ok: bool = True) -> SimpleNamespace:
    return SimpleNamespace(ok=ok, rows=rows, error=None if ok else "boom")


def test_admin_setting_wins_over_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INVOICE_PLATFORM_TPIN", "9999999999")
    monkeypatch.setattr(issue, "run_sql_script", lambda sql: _result(["1002003004"]))
    assert issue.load_platform_tpin() == "1002003004"


@pytest.mark.parametrize("rows", [[], [""], ["   "]])
def test_unset_or_blank_setting_falls_back_to_env(
    monkeypatch: pytest.MonkeyPatch, rows: list[str]
) -> None:
    monkeypatch.setenv("INVOICE_PLATFORM_TPIN", " 9999999999 ")
    monkeypatch.setattr(issue, "run_sql_script", lambda sql: _result(rows))
    assert issue.load_platform_tpin() == "9999999999"


def test_database_error_or_exception_falls_back_and_never_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INVOICE_PLATFORM_TPIN", "9999999999")
    monkeypatch.setattr(issue, "run_sql_script", lambda sql: _result([], ok=False))
    assert issue.load_platform_tpin() == "9999999999"

    def explode(sql: str) -> SimpleNamespace:
        raise RuntimeError("db down")

    monkeypatch.setattr(issue, "run_sql_script", explode)
    assert issue.load_platform_tpin() == "9999999999"


def test_nothing_configured_gives_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INVOICE_PLATFORM_TPIN", raising=False)
    monkeypatch.setattr(issue, "run_sql_script", lambda sql: _result([]))
    assert issue.load_platform_tpin() is None
