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
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.payouts.retry import RetryStats
from app.services.refunds import finish_paid
from app.services.refunds import state as refund_state
from app.services.refunds.state import RefundFinish, complete_refund_from_provider_payout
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
    monkeypatch.setattr(internal_payouts, "relink_lost_payouts", lambda _client: 2)
    body = await internal_payouts.payouts_retry_tick(MagicMock())
    assert body["refunds_finished"] == 3
    assert body["refunds_relinked"] == 2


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


def _lost(
    conn: PgConn,
    *,
    payout: str = "paid",
    refund: str = "processing",
    minutes_old: int = 20,
    payout_ngwee: int = 1000,
    booked: bool = True,
    copies: int = 1,
    held: bool = False,
) -> tuple[str, str]:
    """A refund that never noted its payout; the payout notes the refund."""
    refund_id, order_id, group_id = (str(uuid.uuid4()) for _ in range(3))
    payout_ids = [str(uuid.uuid4()) for _ in range(copies)]
    _insert_order(conn, order_id=order_id, group_id=group_id, status="cancelled")
    script = f"""
        INSERT INTO public.refunds (
          id, order_id, source_key, lane, amount_ngwee, status, breakdown, updated_at
        ) VALUES (
          '{refund_id}', '{order_id}', 'lost-{refund_id}', 1, 1000, '{refund}',
          '{{"phase": "pre_release"}}'::jsonb, now() - interval '{minutes_old} minutes'
        );
    """
    for payout_id in payout_ids:
        script += f"""
        INSERT INTO public.payouts (
          id, vendor_id, amount_ngwee, rail, lenco_reference, status, resolve_snapshot
        ) VALUES (
          '{payout_id}', '{VENDOR_A}', {payout_ngwee}, 'mtn', 'rfd-{payout_id}', '{payout}',
          jsonb_build_object(
            'kind', 'customer_refund', 'refund_id', '{refund_id}', 'held', {str(held).lower()}
          )
        );
        """
    result = conn.run(script)
    assert result.ok, result.error
    if booked:
        post_transaction(
            idempotency_key=f"lost-{refund_id}-ledger",
            template=LedgerTemplate.REFUND_LANE1,
            order_id=order_id,
            refund_id=refund_id,
            refund_ngwee=1000,
        )
    return refund_id, payout_ids[0]


def test_only_a_refund_with_one_sure_payout_is_linked_again(db: PgConn, db_url_env: None) -> None:
    sure = {_lost(db, payout=status) for status in ("paid", "processing", "pending")}
    sure.add(_lost(db, payout="processing", held=True))  # refused by Lenco, kept for a person
    left_alone = {
        _lost(db, payout="failed"),
        _lost(db, refund="failed"),
        _lost(db, refund="completed"),
        _lost(db, minutes_old=10),
        _lost(db, payout_ngwee=999),
        _lost(db, booked=False),
        _lost(db, copies=2),
    }
    found = {(f["refund_id"], f["payout_id"]) for f in finish_paid.refunds_with_a_lost_payout()}
    assert sure <= found
    assert not found & left_alone


def _refund(conn: PgConn, refund_id: str) -> dict[str, Any]:
    result = conn.run(f"SELECT to_jsonb(r)::text FROM public.refunds r WHERE id = '{refund_id}'")
    return dict(json.loads(result.rows[0]))


def _only(refund_id: str) -> list[dict[str, Any]]:
    """What the lookup finds for this refund (other tests leave their own behind)."""
    return [f for f in finish_paid.refunds_with_a_lost_payout(1000) if f["refund_id"] == refund_id]


def test_a_paid_refund_that_lost_its_payout_is_finished(
    db: PgConn,
    db_url_env: None,
    monkeypatch: pytest.MonkeyPatch,
    no_event_job: MagicMock,
) -> None:
    refund_id, payout_id = _lost(db)
    found = _only(refund_id)
    # The fault: the payout's own result finds no refund, so nothing ever finishes it.
    assert complete_refund_from_provider_payout(_PgRefunds(), payout_id=payout_id) is False

    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: found)
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])
    assert finish_paid.relink_lost_payouts(_PgRefunds()) == 1
    row = _refund(db, refund_id)
    assert (row["status"], row["payout_ref"]) == ("awaiting_payout", payout_id)
    assert row["breakdown"]["phase"] == "pre_release"
    assert row["breakdown"]["lenco_reference"] == f"rfd-{payout_id}"
    assert len(row["breakdown"]["ledger_transaction_ids"]) == 1
    assert finish_paid.finish_paid_refunds(_PgRefunds()) == 1
    assert _refund(db, refund_id)["status"] == "completed"
    assert sorted(a["after"]["event"] for a in _audits(db, payout_id)) == [
        "payout_queued",
        "provider_paid",
    ]


def test_two_workers_link_one_refund_once(
    monkeypatch: pytest.MonkeyPatch, db: PgConn, db_url_env: None
) -> None:
    refund_id, payout_id = _lost(db)
    found = _only(refund_id)
    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: found)
    both_read = threading.Barrier(2, timeout=30)
    services = [_PgRefunds(both_read.wait) for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        counts = list(pool.map(finish_paid.relink_lost_payouts, services))

    assert sorted(counts) == [0, 1]
    row = _refund(db, refund_id)
    assert (row["status"], row["payout_ref"]) == ("awaiting_payout", payout_id)
    [audit] = _audits(db, payout_id)
    assert audit["after"]["event"] == "payout_queued"
    assert audit["after"]["payout_ref"] == payout_id


def test_when_the_audit_row_fails_the_link_is_not_put_back(
    monkeypatch: pytest.MonkeyPatch, db: PgConn, db_url_env: None
) -> None:
    refund_id, payout_id = _lost(db)
    found = _only(refund_id)
    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: found)
    with monkeypatch.context() as broken:
        broken.setattr(refund_state, "SYSTEM_ACTOR_ID", "not-a-uuid")
        assert finish_paid.relink_lost_payouts(_PgRefunds()) == 0
    row = _refund(db, refund_id)
    assert (row["status"], row["payout_ref"]) == ("processing", None)
    # Nothing was lost: the next run finds it again.
    assert finish_paid.relink_lost_payouts(_PgRefunds()) == 1
    assert len(_audits(db, payout_id)) == 1


def test_one_link_that_fails_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    lost: list[dict[str, Any]] = [
        {
            "refund_id": name,
            "payout_id": f"payout-{name}",
            "lenco_reference": "rfd-1",
            "breakdown": None,
            "ledger_transaction_ids": [],
        }
        for name in ("missing", "good")
    ]
    service = _service()
    good: dict[str, Any] = {"id": "good", "status": "processing"}
    service.client.tables["refunds"].rows.append(good)
    monkeypatch.setattr(refund_state, "_move_refund_with_audit", move_in_fake(service))
    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: lost)
    assert finish_paid.relink_lost_payouts(service) == 1
    assert good["payout_ref"] == "payout-good"
    assert "could not link" in caplog.text


@pytest.mark.parametrize("now_is", ["completed", "awaiting_payout", "failed"])
def test_a_refund_moved_after_the_read_is_not_linked_audited_or_counted(
    monkeypatch: pytest.MonkeyPatch, db: PgConn, db_url_env: None, now_is: str
) -> None:
    refund_id, payout_id = _lost(db)
    found = _only(refund_id)
    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: found)

    def _another_run_moves_it() -> None:
        moved = db.run(
            f"UPDATE public.refunds SET status = '{now_is}', payout_ref = '{payout_id}'"
            f" WHERE id = '{refund_id}'"
        )
        assert moved.ok, moved.error

    assert finish_paid.relink_lost_payouts(_PgRefunds(_another_run_moves_it)) == 0
    row = _refund(db, refund_id)
    assert row["status"] == now_is
    assert row["breakdown"] == {"phase": "pre_release"}
    assert _audits(db, payout_id) == []


def test_a_failed_lookup_links_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    down = SqlResult(ok=False, rows=[], error="down")
    monkeypatch.setattr(finish_paid, "run_sql_script", lambda _s: down)
    assert finish_paid.relink_lost_payouts(MagicMock()) == 0
