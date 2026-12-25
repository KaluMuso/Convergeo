"""A refund whose payout is already paid is finished by the next retry run."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.routers import internal_payouts
from app.services.db import SqlResult
from app.services.payouts.retry import RetryStats
from app.services.refunds import finish_paid
from tests.rls.conftest import PgConn
from tests.test_refund_provider_authority import FakeService
from tests.test_release_accounting import VENDOR_A, _insert_order, db, db_url_env

__all__ = ["db", "db_url_env"]


def _service(*refunds: tuple[str, str]) -> FakeService:
    service = FakeService()
    service.client.tables["refunds"].rows.extend(
        {
            "id": str(uuid.uuid4()),
            "order_id": str(uuid.uuid4()),
            "status": status,
            "payout_ref": payout_id,
            "breakdown": {},
        }
        for payout_id, status in refunds
    )
    return service


@pytest.fixture
def no_event_job(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    sync = MagicMock()
    monkeypatch.setattr("app.services.events.refund_jobs.sync_event_refund_job_for_refund", sync)
    return sync


def test_waiting_refund_is_completed_with_one_audit_row(
    monkeypatch: pytest.MonkeyPatch, no_event_job: MagicMock
) -> None:
    payout_id = str(uuid.uuid4())
    service = _service((payout_id, "awaiting_payout"))
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])

    assert finish_paid.finish_paid_refunds(service) == 1
    assert finish_paid.finish_paid_refunds(service) == 1

    assert service.client.tables["refunds"].rows[0]["status"] == "completed"
    assert len(service.client.tables["audit_log"].rows) == 1


def test_one_failure_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    seen: list[str] = []

    def _notify(_client: Any, *, payout_id: str, provider_status: str) -> None:
        seen.append(payout_id)
        if payout_id == "bad":
            raise RuntimeError("database down")

    monkeypatch.setattr(finish_paid, "_notify_customer_refund_paid", _notify)
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: ["bad", "good"])
    assert finish_paid.finish_paid_refunds(MagicMock()) == 1
    assert seen == ["bad", "good"]
    assert "already paid" in caplog.text


def test_failed_lookup_finishes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        finish_paid, "run_sql_script", lambda _s: SqlResult(ok=False, rows=[], error="down")
    )
    assert finish_paid.finish_paid_refunds(MagicMock()) == 0


@pytest.mark.asyncio
async def test_the_retry_run_finishes_them(monkeypatch: pytest.MonkeyPatch) -> None:
    stats = RetryStats(scanned=0, completed=0, retried=0, dead_lettered=0, skipped=0)
    monkeypatch.setattr(internal_payouts, "_lenco_adapters", lambda: (MagicMock(), MagicMock()))
    monkeypatch.setattr(internal_payouts, "retry_pending_payouts", AsyncMock(return_value=stats))
    monkeypatch.setattr(internal_payouts, "finish_paid_refunds", lambda _client: 3)
    body = await internal_payouts.payouts_retry_tick(MagicMock())
    assert body["refunds_finished"] == 3


def _insert(
    conn: PgConn, *, payout: str, refund: str, kind: str = "customer_refund", minute: int = 0
) -> str:
    payout_id, order_id, group_id = (str(uuid.uuid4()) for _ in range(3))
    _insert_order(conn, order_id=order_id, group_id=group_id, status="cancelled")
    result = conn.run(
        f"""
        INSERT INTO public.payouts (
          id, vendor_id, amount_ngwee, rail, lenco_reference, status, resolve_snapshot
        ) VALUES (
          '{payout_id}', '{VENDOR_A}', 1000, 'mtn', 'rfd-{payout_id}', '{payout}',
          '{{"kind": "{kind}"}}'::jsonb
        );
        INSERT INTO public.refunds (
          order_id, source_key, lane, amount_ngwee, status, payout_ref, created_at
        ) VALUES (
          '{order_id}', 'finish-{payout_id}', 1, 1000, '{refund}', '{payout_id}',
          '2026-12-01T00:{minute:02d}:00Z'
        );
        """
    )
    assert result.ok, result.error
    return payout_id


def test_only_paid_refund_payouts_with_a_waiting_refund_are_found(
    db: PgConn, db_url_env: None
) -> None:
    newer = _insert(db, payout="paid", refund="awaiting_payout", minute=2)
    older = _insert(db, payout="paid", refund="awaiting_payout", minute=1)
    others = [
        _insert(db, payout="pending", refund="awaiting_payout"),
        _insert(db, payout="processing", refund="awaiting_payout"),
        _insert(db, payout="failed", refund="awaiting_payout"),
        _insert(db, payout="paid", refund="completed"),
        _insert(db, payout="paid", refund="failed"),
        _insert(db, payout="paid", refund="manual_review"),
        _insert(db, payout="paid", refund="awaiting_payout", kind="vendor"),
    ]
    found = finish_paid.payouts_paid_with_refund_waiting()
    assert [p for p in found if p in {newer, older, *others}] == [older, newer]
    assert len(finish_paid.payouts_paid_with_refund_waiting(1)) == 1
