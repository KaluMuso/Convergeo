"""A refund whose payout is already paid is finished by the next retry run."""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.routers import internal_payouts
from app.services.db import SqlResult, run_sql_script
from app.services.payouts.retry import RetryStats
from app.services.refunds import finish_paid
from app.services.refunds import state as refund_state
from app.services.refunds.state import RefundFinish
from tests.rls.conftest import PgConn
from tests.test_refund_provider_authority import FakeService, move_in_fake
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
    monkeypatch.setattr(refund_state, "_move_refund_with_audit", move_in_fake(service))
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])

    assert finish_paid.finish_paid_refunds(service) == 1
    # Nothing moved the second time, so nothing is counted.
    assert finish_paid.finish_paid_refunds(service) == 0

    assert service.client.tables["refunds"].rows[0]["status"] == "completed"
    assert len(service.client.tables["audit_log"].rows) == 1


def test_one_failure_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    seen: list[str] = []

    def _notify(_client: Any, *, payout_id: str, provider_status: str) -> RefundFinish:
        seen.append(payout_id)
        if payout_id == "bad":
            raise RuntimeError("database down")
        return RefundFinish.FINISHED

    monkeypatch.setattr(finish_paid, "_notify_customer_refund_paid", _notify)
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: ["bad", "good"])
    assert finish_paid.finish_paid_refunds(MagicMock()) == 1
    assert seen == ["bad", "good"]
    assert "already paid" in caplog.text


@pytest.mark.parametrize("status", ["failed", "processing", "completed"])
def test_a_refund_this_run_did_not_finish_is_not_counted(
    monkeypatch: pytest.MonkeyPatch, no_event_job: MagicMock, status: str
) -> None:
    payout_id = str(uuid.uuid4())
    service = _service((payout_id, status))
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])
    assert finish_paid.finish_paid_refunds(service) == 0
    assert service.client.tables["refunds"].rows[0]["status"] == status
    assert service.client.tables["audit_log"].rows == []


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


class _PgRefunds:
    """Reads of ``refunds`` from the real database, for the two lookups completion makes.

    ``after_first_read`` runs once the first read has its answer and before the caller
    acts on it, so a test can line two workers up on the same stale status.
    """

    def __init__(self, after_first_read: Callable[[], object] = lambda: None) -> None:
        self.client = self
        self._after_first_read: Callable[[], object] | None = after_first_read
        self._where: list[str] = []
        self._single = False

    def table(self, name: str) -> _PgRefunds:
        assert name == "refunds"
        self._where = []
        self._single = False
        return self

    def select(self, _columns: str) -> _PgRefunds:
        return self

    def eq(self, column: str, value: str) -> _PgRefunds:
        self._where.append(f"{column} = '{value}'")
        return self

    def order(self, _column: str, *, desc: bool = False) -> _PgRefunds:
        return self

    def limit(self, _count: int) -> _PgRefunds:
        return self

    def maybe_single(self) -> _PgRefunds:
        self._single = True
        return self

    def execute(self) -> MagicMock:
        result = run_sql_script(
            f"SELECT to_jsonb(r)::text FROM public.refunds r WHERE {' AND '.join(self._where)}"
        )
        assert result.ok, result.error
        rows = [json.loads(row) for row in result.rows]
        hook, self._after_first_read = self._after_first_read, None
        if hook is not None:
            hook()
        return MagicMock(data=(rows[0] if rows else None) if self._single else rows)


def _status(conn: PgConn, payout_id: str) -> str:
    return conn.run(f"SELECT status FROM public.refunds WHERE payout_ref = '{payout_id}'").rows[0]


def _audits(conn: PgConn, payout_id: str) -> list[dict[str, Any]]:
    result = conn.run(
        f"""
        SELECT to_jsonb(a)::text FROM public.audit_log a
        JOIN public.refunds r ON r.id = a.entity_id
        WHERE r.payout_ref = '{payout_id}' AND a.action = 'refund.transition'
        """
    )
    assert result.ok, result.error
    return [json.loads(row) for row in result.rows]


def test_two_workers_finish_one_refund_once(
    monkeypatch: pytest.MonkeyPatch, no_event_job: MagicMock, db: PgConn, db_url_env: None
) -> None:
    payout_id = _insert(db, payout="paid", refund="awaiting_payout")
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])
    both_read = threading.Barrier(2, timeout=30)
    services = [_PgRefunds(both_read.wait) for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        counts = list(pool.map(finish_paid.finish_paid_refunds, services))

    assert sorted(counts) == [0, 1]
    assert _status(db, payout_id) == "completed"
    [audit] = _audits(db, payout_id)
    assert audit["before"] == {"status": "awaiting_payout"}
    assert audit["after"]["event"] == "provider_paid"
    assert audit["after"]["from_status"] == "awaiting_payout"
    assert audit["after"]["to_status"] == "completed"
    assert audit["after"]["payout_ref"] == payout_id


def test_a_refund_moved_elsewhere_after_the_read_is_left_alone(
    db: PgConn, db_url_env: None
) -> None:
    payout_id = _insert(db, payout="paid", refund="awaiting_payout")

    def _fail_it() -> None:
        moved = db.run(
            f"UPDATE public.refunds SET status = 'failed' WHERE payout_ref = '{payout_id}'"
        )
        assert moved.ok, moved.error

    outcome = refund_state.finish_refund_from_provider_payout(
        _PgRefunds(_fail_it), payout_id=payout_id
    )
    assert outcome is RefundFinish.DECLINED
    assert _status(db, payout_id) == "failed"
    assert _audits(db, payout_id) == []


def test_when_the_audit_row_fails_the_refund_stays_waiting(
    monkeypatch: pytest.MonkeyPatch, no_event_job: MagicMock, db: PgConn, db_url_env: None
) -> None:
    payout_id = _insert(db, payout="paid", refund="awaiting_payout")
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])
    with monkeypatch.context() as broken:
        # audit_log.actor is a uuid column, so the database refuses this audit row.
        broken.setattr(refund_state, "SYSTEM_ACTOR_ID", "not-a-uuid")
        assert finish_paid.finish_paid_refunds(_PgRefunds()) == 0
    assert _status(db, payout_id) == "awaiting_payout"
    assert _audits(db, payout_id) == []

    # The next run finishes it.
    assert finish_paid.finish_paid_refunds(_PgRefunds()) == 1
    assert _status(db, payout_id) == "completed"
    assert len(_audits(db, payout_id)) == 1
