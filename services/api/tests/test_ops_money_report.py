"""Read-only ops-money report: counts and totals only, never raises on a bad source."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from app.routers import internal_n8n_reports as reports
from app.services.payments.lenco.reconciliation import (
    LencoReconciliationAdapter,
    LencoReconciliationError,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Table:
    def __init__(
        self, name: str, rows: list[dict[str, Any]], log: list[tuple[str, str, Any]]
    ) -> None:
        self._name, self._rows, self._log = name, rows, log

    def _rec(self, op: str, *a: Any) -> _Table:
        self._log.append((self._name, op, a))
        return self

    def select(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def eq(self, *a: Any) -> _Table:
        return self._rec("eq", *a)

    def gte(self, *a: Any) -> _Table:
        return self._rec("gte", *a)

    def lt(self, *a: Any) -> _Table:
        return self._rec("lt", *a)

    def in_(self, *a: Any) -> _Table:
        return self._rec("in", *a)

    def is_(self, *a: Any) -> _Table:
        return self._rec("is", *a)

    def limit(self, *_a: Any) -> _Table:
        return self

    def order(self, *_a: Any) -> _Table:
        return self

    def range(self, start: int, end: int) -> _Table:
        self._log.append((self._name, "range", (start, end)))
        return _Table(self._name, self._rows[start : end + 1], self._log)

    def __getattr__(self, name: str) -> Any:
        if name in {"insert", "update", "upsert", "delete", "rpc"}:
            raise AssertionError(f"read-only report attempted a write: {name}")
        raise AttributeError(name)

    def execute(self) -> Any:
        return SimpleNamespace(data=self._rows, count=len(self._rows))


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables
        self.log: list[tuple[str, str, Any]] = []
        self.client = self

    def table(self, name: str) -> _Table:
        return _Table(name, self._tables.get(name, []), self.log)


def _prep(monkeypatch: pytest.MonkeyPatch, total: int = 25_000) -> None:
    monkeypatch.setattr(reports, "build_payout_prep", lambda _c: {"ready_total_ngwee": total})


def test_report_has_only_counts_and_totals(monkeypatch: pytest.MonkeyPatch) -> None:
    _prep(monkeypatch)
    client = _Client(
        {
            "webhook_events": [{"id": "w1"}, {"id": "w2"}],
            "payments": [{"id": "p1"}],
            "payouts": [{"amount_ngwee": 5_000}],
            "vendor_listings": [{"id": "l1"}] * 3,
        }
    )
    out = reports.build_ops_money(client, lenco_balance_ngwee=100_000)
    assert out["lenco_webhook_bad_signature_15m"] == 2
    assert out["payments_stuck_30m"] == 1
    # ready 25_000 + pending 5_000 + processing 5_000 (same fake rows for both statuses)
    assert out["payouts_due_ngwee"] == 35_000
    assert out["lenco_available_balance_ngwee"] == 100_000
    assert out["in_stock_listings"] == 3
    assert set(out) == {
        "generated_at",
        "lenco_webhook_bad_signature_15m",
        "lenco_webhook_unprocessed_10m",
        "payments_stuck_30m",
        "lenco_available_balance_ngwee",
        "payouts_due_ngwee",
        "in_stock_listings",
        "clips_stuck_screening_30m",
    }


def test_stuck_payments_only_look_at_open_statuses_older_than_30_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prep(monkeypatch)
    client = _Client({})
    reports.build_ops_money(client, lenco_balance_ngwee=None)
    pay = [(op, a) for t, op, a in client.log if t == "payments"]
    assert ("in", ("status", ["initiated", "pending"])) in pay
    assert any(op == "lt" and a[0] == "updated_at" for op, a in pay)
    assert any(op == "gte" and a[0] == "created_at" for op, a in pay)


def test_unprocessed_webhooks_use_is_null_and_a_grace_period(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prep(monkeypatch)
    client = _Client({})
    reports.build_ops_money(client, lenco_balance_ngwee=None)
    wh = [(op, a) for t, op, a in client.log if t == "webhook_events"]
    assert ("is", ("processed_at", "null")) in wh
    assert any(op == "lt" and a[0] == "created_at" for op, a in wh)
    assert ("eq", ("provider", "lenco")) in wh


def test_stuck_clips_are_those_in_screening_for_30_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prep(monkeypatch)
    client = _Client({"video_clips": [{"id": "c1"}, {"id": "c2"}]})
    before = datetime.now(UTC) - timedelta(minutes=30)
    out = reports.build_ops_money(client, lenco_balance_ngwee=None)
    after = datetime.now(UTC) - timedelta(minutes=30)
    assert out["clips_stuck_screening_30m"] == 2
    asked = [(op, a) for t, op, a in client.log if t == "video_clips"]
    assert ("eq", ("status", "screening")) in asked
    # No lower bound: a clip that nobody handled stays in the count.
    assert [op for op, _ in asked] == ["eq", "lt"]
    column, limit = next(a for op, a in asked if op == "lt")
    assert column == "updated_at"
    assert before <= datetime.fromisoformat(limit) <= after


def test_broken_clip_count_does_not_hide_the_money_signals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _prep(monkeypatch)
    client = _Client({"payments": [{"id": "p"}]})
    real = client.table

    def table(name: str) -> _Table:
        if name == "video_clips":
            raise RuntimeError("clips unreadable")
        return real(name)

    monkeypatch.setattr(client, "table", table)
    out = reports.build_ops_money(client, lenco_balance_ngwee=7)
    assert out["clips_stuck_screening_30m"] is None
    assert out["payments_stuck_30m"] == 1


def test_broken_payout_prep_does_not_hide_other_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_c: Any) -> dict[str, Any]:
        raise RuntimeError("prep failed")

    monkeypatch.setattr(reports, "build_payout_prep", boom)
    out = reports.build_ops_money(_Client({"payments": [{"id": "p"}]}), lenco_balance_ngwee=7)
    assert out["payouts_due_ngwee"] is None
    assert out["payments_stuck_30m"] == 1


def test_balance_is_none_without_account_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LENCO_ACCOUNT_ID", raising=False)
    assert asyncio.run(reports._lenco_available_balance_ngwee()) is None


def test_balance_is_none_when_lenco_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "acc-1")

    async def fail(self: Any) -> int:
        raise LencoReconciliationError("upstream 401", upstream_status=401)

    monkeypatch.setattr(LencoReconciliationAdapter, "fetch_available_balance_ngwee", fail)
    assert asyncio.run(reports._lenco_available_balance_ngwee()) is None


def _adapter(
    accounts: list[dict[str, Any]], account_id: str = "acc-1"
) -> LencoReconciliationAdapter:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/accounts"
        return httpx.Response(200, json={"status": True, "data": accounts})

    http = httpx.AsyncClient(base_url="https://lenco.test", transport=httpx.MockTransport(handler))
    return LencoReconciliationAdapter(configured_account_id=account_id, http_client=http, token="t")


def _acct(id_: str, avail: str) -> dict[str, Any]:
    return {"id": id_, "currency": "ZMW", "availableBalance": avail, "ledgerBalance": avail}


def test_adapter_returns_available_balance_in_ngwee_with_decimal() -> None:
    adapter = _adapter([_acct("other", "9.00"), _acct("acc-1", "1234.56")])
    assert asyncio.run(adapter.fetch_available_balance_ngwee()) == 123_456


def test_adapter_rejects_unknown_account_instead_of_guessing() -> None:
    adapter = _adapter([_acct("other", "9.00")])
    with pytest.raises(LencoReconciliationError):
        asyncio.run(adapter.fetch_available_balance_ngwee())


def test_route_requires_the_internal_token() -> None:
    route = next(r for r in reports.router.routes if getattr(r, "path", "").endswith("/ops-money"))
    deps = [d.call for d in route.dependant.dependencies]  # type: ignore[attr-defined]
    from app.routers.internal_n8n import require_internal_n8n_token

    assert require_internal_n8n_token in deps


def test_payouts_sum_pages_past_1000_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    _prep(monkeypatch, total=0)
    rows = [{"amount_ngwee": 1}] * 2500
    out = reports.build_ops_money(_Client({"payouts": rows}), lenco_balance_ngwee=None)
    # pending + processing each see all 2500 rows (same fake rows for both statuses)
    assert out["payouts_due_ngwee"] == 5000


def test_balance_is_none_when_token_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unset LENCO_API_TOKEN raises KeyError inside the adapter; the report must not 500."""
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "acc-1")
    monkeypatch.delenv("LENCO_API_TOKEN", raising=False)
    assert asyncio.run(reports._lenco_available_balance_ngwee()) is None


def test_report_performs_zero_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    _prep(monkeypatch)
    # _Table raises AssertionError on any write verb; reaching the end proves none was used.
    reports.build_ops_money(_Client({"payouts": [{"amount_ngwee": 1}]}), lenco_balance_ngwee=1)


def _http_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from app.main import create_app

    monkeypatch.setenv("INTERNAL_N8N_TOKEN", "t" * 40)
    app: FastAPI = create_app()
    return TestClient(app, raise_server_exceptions=False)


def test_endpoint_rejects_missing_and_wrong_token_with_401(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _http_client(monkeypatch)
    path = "/internal/n8n/reports/ops-money"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"X-Internal-Token": "wrong"}).status_code == 401
