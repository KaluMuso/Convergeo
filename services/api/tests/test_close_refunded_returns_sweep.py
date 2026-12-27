"""A return whose close failed after its refund was paid is closed by the next retry run."""

from __future__ import annotations

import json
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.routers import internal_payouts
from app.services.db import SqlResult, run_sql_script
from app.services.payouts.retry import RetryStats
from app.services.refunds.state import complete_refund_from_provider_payout
from app.services.returns import close_refunded
from app.services.returns.close_refunded import close_refunded_returns
from tests.rls.conftest import PgConn
from tests.test_release_accounting import VENDOR_A, _insert_order, db, db_url_env

__all__ = ["db", "db_url_env"]


def _seed(
    conn: PgConn,
    *,
    key: str = "return-{id}",
    lane: int = 2,
    return_status: str = "requested",
    refund_status: str = "completed",
) -> tuple[str, str]:
    """One return and its refund. Returns (return id, payout id)."""
    return_id, order_id, group_id, payout_id = (str(uuid.uuid4()) for _ in range(4))
    _insert_order(conn, order_id=order_id, group_id=group_id, status="completed")
    result = conn.run(
        f"""
        INSERT INTO public.payouts (
          id, vendor_id, amount_ngwee, rail, lenco_reference, status, resolve_snapshot
        ) VALUES (
          '{payout_id}', '{VENDOR_A}', 1000, 'mtn', 'rfd-{payout_id}', 'paid',
          '{{"kind": "customer_refund"}}'::jsonb
        );
        INSERT INTO public.returns (id, order_item_id, lane, status)
        SELECT '{return_id}', id, {lane}, '{return_status}'
        FROM public.order_items WHERE order_id = '{order_id}';
        INSERT INTO public.refunds (
          order_id, source_key, lane, amount_ngwee, status, payout_ref
        ) VALUES (
          '{order_id}', '{key.format(id=return_id)}', {lane}, 1000, '{refund_status}',
          '{payout_id}'
        );
        """
    )
    assert result.ok, result.error
    return return_id, payout_id


def _return_status(conn: PgConn, return_id: str) -> str:
    return conn.run(f"SELECT status FROM public.returns WHERE id = '{return_id}'").rows[0]


class _Query:
    """The few table calls completion makes, against the real database."""

    def __init__(self, table: str, fail_updates: bool) -> None:
        self._table = table
        self._fail_updates = fail_updates
        self._set: dict[str, Any] | None = None
        self._where: list[str] = []

    def select(self, _columns: str) -> _Query:
        return self

    def update(self, values: dict[str, Any]) -> _Query:
        self._set = values
        return self

    def insert(self, _values: dict[str, Any]) -> MagicMock:
        return MagicMock()

    def eq(self, column: str, value: Any) -> _Query:
        self._where.append(f"{column} = '{value}'")
        return self

    def order(self, _column: str, *, desc: bool = False) -> _Query:
        return self

    def limit(self, _count: int) -> _Query:
        return self

    def execute(self) -> MagicMock:
        where = " AND ".join(self._where)
        if self._set is None:
            script = f"SELECT to_jsonb(t)::text FROM public.{self._table} t WHERE {where}"
        else:
            if self._fail_updates:
                raise ConnectionError("database blip")
            changes = ", ".join(f"{column} = '{value}'" for column, value in self._set.items())
            script = f"UPDATE public.{self._table} SET {changes} WHERE {where}"
        result = run_sql_script(script)
        assert result.ok, result.error
        return MagicMock(data=[json.loads(row) for row in result.rows])


class _Service:
    """Every update of ``returns`` fails; everything else works."""

    def __init__(self) -> None:
        self.client = self

    def table(self, name: str) -> _Query:
        return _Query(name, fail_updates=name == "returns")


def _refund_status(conn: PgConn, payout_id: str) -> str:
    return conn.run(f"SELECT status FROM public.refunds WHERE payout_ref = '{payout_id}'").rows[0]


def test_a_close_that_failed_once_is_repaired_without_a_second_callback(
    db: PgConn, db_url_env: None
) -> None:
    return_id, payout_id = _seed(db, refund_status="awaiting_payout")

    assert complete_refund_from_provider_payout(_Service(), payout_id=payout_id) is True
    assert _refund_status(db, payout_id) == "completed"
    assert _return_status(db, return_id) == "requested"

    # The provider is never heard from again; the next run closes the return by itself.
    assert close_refunded_returns() >= 1
    assert _return_status(db, return_id) == "completed"
    assert close_refunded_returns() == 0


@pytest.mark.parametrize(
    "case",
    [
        {"lane": 1},
        {"lane": 1, "key": "return-{id}-refund", "return_status": "approved"},
        {"key": "return-{id}-refund"},
        {"key": "refund-order-{id}"},
        {"return_status": "rejected"},
        {"return_status": "approved"},
        {"refund_status": "awaiting_payout"},
        {"refund_status": "manual_review"},
        {"refund_status": "failed"},
    ],
    ids=str,
)
def test_every_other_return_is_left_alone(
    db: PgConn, db_url_env: None, case: dict[str, Any]
) -> None:
    return_id, _payout_id = _seed(db, **case)
    close_refunded_returns()
    assert _return_status(db, return_id) == case.get("return_status", "requested")


def test_a_failed_sweep_is_logged_and_closes_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(
        close_refunded, "run_sql_script", lambda _s: SqlResult(ok=False, rows=[], error="down")
    )
    assert close_refunded_returns() == 0
    assert "could not close returns" in caplog.text


@pytest.mark.asyncio
async def test_the_payout_retry_run_does_it(monkeypatch: pytest.MonkeyPatch) -> None:
    stats = RetryStats(scanned=0, completed=0, retried=0, dead_lettered=0, skipped=0)
    monkeypatch.setattr(internal_payouts, "_lenco_adapters", lambda: (MagicMock(), MagicMock()))
    monkeypatch.setattr(internal_payouts, "retry_pending_payouts", AsyncMock(return_value=stats))
    monkeypatch.setattr(internal_payouts, "close_refunded_returns", lambda: 2)
    body = await internal_payouts.payouts_retry_tick(MagicMock())
    assert body["returns_closed"] == 2
