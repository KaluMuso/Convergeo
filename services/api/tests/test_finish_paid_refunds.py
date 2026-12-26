"""A refund whose payout is already paid is finished by the next retry run."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.routers import internal_payouts
from app.services.db import SqlResult
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.payouts.retry import RetryStats
from app.services.refunds import finish_paid
from app.services.refunds import state as refund_state
from app.services.refunds.state import complete_refund_from_provider_payout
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


def test_a_paid_refund_that_lost_its_payout_is_finished(
    db: PgConn,
    db_url_env: None,
    monkeypatch: pytest.MonkeyPatch,
    no_event_job: MagicMock,
) -> None:
    refund_id, payout_id = _lost(db)
    found = [f for f in finish_paid.refunds_with_a_lost_payout() if f["refund_id"] == refund_id]
    service = _service()
    row: dict[str, Any] = {"id": refund_id, "status": "processing", "breakdown": {}}
    service.client.tables["refunds"].rows.append(row)
    # The fault: the payout's own result finds no refund, so nothing ever finishes it.
    assert complete_refund_from_provider_payout(service, payout_id=payout_id) is False

    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: found)
    monkeypatch.setattr(finish_paid, "payouts_paid_with_refund_waiting", lambda _l: [payout_id])
    assert finish_paid.relink_lost_payouts(service) == 1
    assert (row["status"], row["payout_ref"]) == ("awaiting_payout", payout_id)
    assert row["breakdown"]["phase"] == "pre_release"
    assert row["breakdown"]["lenco_reference"] == f"rfd-{payout_id}"
    assert len(row["breakdown"]["ledger_transaction_ids"]) == 1
    assert finish_paid.finish_paid_refunds(service) == 1
    assert row["status"] == "completed"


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
    monkeypatch.setattr(finish_paid, "refunds_with_a_lost_payout", lambda _l: lost)
    assert finish_paid.relink_lost_payouts(service) == 1
    assert good["payout_ref"] == "payout-good"
    assert "could not link" in caplog.text


def test_a_refund_finished_meanwhile_is_not_set_back(monkeypatch: pytest.MonkeyPatch) -> None:
    service = _service()
    row: dict[str, Any] = {"id": "r1", "status": "completed", "payout_ref": "p1"}
    service.client.tables["refunds"].rows.append(row)
    seen_before = {**row, "status": "processing"}
    monkeypatch.setattr(refund_state, "_load_refund_row", lambda *_a: seen_before)
    refund_state.mark_refund_awaiting_payout(service, refund_id="r1", payout_ref="p1", breakdown={})
    assert row["status"] == "completed"


def test_a_failed_lookup_links_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    down = SqlResult(ok=False, rows=[], error="down")
    monkeypatch.setattr(finish_paid, "run_sql_script", lambda _s: down)
    assert finish_paid.relink_lost_payouts(MagicMock()) == 0
