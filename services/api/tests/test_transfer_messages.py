"""Lenco transfer messages finish a sent payout, only after Lenco confirms, never by sending."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.services.payments.base import ProviderOutcome, ProviderResult
from app.services.payments.reconcile import drain_pending_webhook_events
from app.services.payouts import transfer_messages
from app.services.payouts.retry import retry_payout_row
from app.services.payouts.transfer_messages import (
    LENCO_CALLS_PER_TICK,
    TRANSFER_MESSAGES_ENV,
    TransferMessageStats,
    settle_transfer_messages,
)
from tests.test_payouts import _processing_payout_row
from tests.test_reconcile import FakeQuery, FakeServiceClient, _seed_webhook

NOW = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)
REFERENCE = "pay-msg-1"


@pytest.fixture(autouse=True)
def _switch_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TRANSFER_MESSAGES_ENV, "true")
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "lenco-acct-1")
    monkeypatch.setenv("ENV", "development")
    monkeypatch.delenv("PAYOUTS_ENABLED", raising=False)


@pytest.fixture
def ledger() -> Iterator[MagicMock]:
    with (
        patch("app.services.payouts.retry._post_payout_ledger", return_value="txn-1") as post,
        patch("app.services.payouts.retry.book_transfer_fee"),
    ):
        yield post


@pytest.fixture
def shop_told() -> Iterator[MagicMock]:
    with patch("app.services.payouts.retry._notify_vendor_payout") as notify:
        yield notify


@pytest.fixture
def service() -> FakeServiceClient:
    return FakeServiceClient()


@pytest.fixture(autouse=True)
def _json_paths() -> Iterator[None]:
    """The shared fake has no JSON-path lookup; model the two paths used here."""
    plain = FakeQuery._row_matches

    def matches(self: FakeQuery, row: dict[str, Any]) -> bool:
        dispatch = (row.get("resolve_snapshot") or {}).get("dispatch") or {}
        return plain(
            self,
            {
                **row,
                "raw->>event": (row.get("raw") or {}).get("event"),
                "resolve_snapshot->dispatch->>state": dispatch.get("state"),
            },
        )

    with patch.object(FakeQuery, "_row_matches", matches):
        yield


def _payout(
    service: FakeServiceClient, reference: str = REFERENCE, **changes: Any
) -> dict[str, Any]:
    row = {**_processing_payout_row(reference=reference), **changes}
    service.client.table("payouts").rows.append(row)
    return row


def _message(
    service: FakeServiceClient,
    reference: str = REFERENCE,
    event: str = "transfer.successful",
    age: timedelta = timedelta(minutes=1),
) -> dict[str, Any]:
    row_id = _seed_webhook(
        service,
        event_id=str(uuid.uuid4()),
        event=event,
        reference=reference,
        status=event.removeprefix("transfer."),
        created_at=(NOW - age).isoformat(),
    )
    return next(r for r in service.client.table("webhook_events").rows if r["id"] == row_id)


def _lenco(
    outcome: ProviderOutcome = ProviderOutcome.SUCCESSFUL,
    *,
    reference: str = REFERENCE,
    amount: str = "300.00",
) -> MagicMock:
    result = ProviderResult(
        requested_reference=reference,
        outcome=outcome,
        reference=reference,
        status=outcome.value,
        amount_major=amount,
        currency="ZMW",
        provider_reference="lenco-1",
        debit_account_id="lenco-acct-1",
        destination={"type": "mobile-money", "phone": "0961111111", "operator": "mtn"},
    )
    return MagicMock(query_transfer_status=AsyncMock(return_value=result))


async def _tick(
    service: FakeServiceClient, lenco: MagicMock, now: datetime = NOW
) -> TransferMessageStats:
    return await settle_transfer_messages(service, query_transfer_status=lenco, now=now)


async def test_success_message_settles_the_payout_once(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    payout, first, repeat = _payout(service), _message(service), _message(service)
    lenco = _lenco()

    stats = await _tick(service, lenco)
    again = await _tick(service, lenco)

    assert (stats.settled, again.settled) == (2, 0)
    assert payout["status"] == "paid"
    assert first["processed_at"] and repeat["processed_at"]
    lenco.query_transfer_status.assert_awaited_once_with(REFERENCE)
    ledger.assert_called_once()
    shop_told.assert_called_once()


async def test_message_alone_is_not_proof(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    """The message says successful, Lenco says pending: nothing is recorded as paid."""
    payout, message = _payout(service), _message(service)

    stats = await _tick(service, _lenco(ProviderOutcome.PENDING))

    assert stats.waiting == 1
    assert payout["status"] == "processing"
    assert message["processed_at"] is None
    ledger.assert_not_called()
    shop_told.assert_not_called()


async def test_waiting_message_is_not_asked_again_during_the_pause(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    payout = _payout(service)
    _message(service)
    await _tick(service, _lenco(ProviderOutcome.PENDING))
    lenco = _lenco()

    assert (await _tick(service, lenco, NOW + timedelta(seconds=1))).waiting == 1
    lenco.query_transfer_status.assert_not_awaited()
    assert (await _tick(service, lenco, NOW + timedelta(hours=1))).settled == 1
    assert payout["status"] == "paid"


async def test_failed_transfer_is_held_and_the_shop_is_told(
    service: FakeServiceClient,
    ledger: MagicMock,
    shop_told: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    payout, message = _payout(service), _message(service, event="transfer.failed")

    with caplog.at_level(logging.ERROR):
        stats = await _tick(service, _lenco(ProviderOutcome.FAILED))

    assert stats.needs_a_person == 1
    assert payout["status"] == "processing"
    assert payout["resolve_snapshot"]["held"] is True
    assert message["processed_at"]
    ledger.assert_not_called()
    assert shop_told.call_args.kwargs == {"sent": False}
    assert [getattr(r, "alert", None) for r in caplog.records] == ["payout_transfer_needs_review"]


async def test_failed_message_after_paid_goes_to_a_person(
    service: FakeServiceClient, ledger: MagicMock
) -> None:
    payout = _payout(service, status="paid")
    _message(service, event="transfer.failed")
    lenco = _lenco()

    assert (await _tick(service, lenco)).needs_a_person == 1
    assert payout["status"] == "paid"
    lenco.query_transfer_status.assert_not_awaited()


async def test_wrong_amount_is_held(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    payout, message = _payout(service), _message(service)

    assert (await _tick(service, _lenco(amount="299.99"))).needs_a_person == 1
    assert payout["status"] == "processing"
    assert payout["resolve_snapshot"]["held"] is True
    assert message["processed_at"]
    ledger.assert_not_called()


async def test_payout_that_was_never_sent_is_not_sent(
    service: FakeServiceClient, ledger: MagicMock
) -> None:
    payout = _payout(
        service, status="pending", resolve_snapshot={"dispatch": {"state": "never_sent"}}
    )
    _message(service)
    lenco = _lenco()

    with patch.object(transfer_messages, "retry_payout_row") as retry:
        assert (await _tick(service, lenco)).needs_a_person == 1

    retry.assert_not_called()
    lenco.query_transfer_status.assert_not_awaited()
    assert payout["status"] == "pending"
    with pytest.raises(RuntimeError):
        await transfer_messages._never_send(amount_ngwee=1)


@pytest.mark.parametrize(
    "tamper",
    [{"signature_valid": False}, {"payload_sha256": "0" * 64}, {"verified_at": None}],
)
async def test_untrusted_message_is_ignored(
    service: FakeServiceClient, ledger: MagicMock, tamper: dict[str, Any]
) -> None:
    payout, message = _payout(service), _message(service)
    message.update(tamper)
    lenco = _lenco()

    assert await _tick(service, lenco) == TransferMessageStats()
    lenco.query_transfer_status.assert_not_awaited()
    assert payout["status"] == "processing"
    drain_pending_webhook_events(service)
    assert message["quarantine_reason"] == "untrusted_webhook_evidence"


async def test_refund_payout_completes_its_refund_without_the_shop_ledger(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    payout = _payout(service, "rfd-msg-1")
    payout["resolve_snapshot"]["kind"] = "customer_refund"
    refund = {
        "id": str(uuid.uuid4()),
        "order_id": str(uuid.uuid4()),
        "status": "awaiting_payout",
        "payout_ref": payout["id"],
    }
    service.client.table("refunds").rows.append(refund)
    _message(service, "rfd-msg-1")

    assert (await _tick(service, _lenco(reference="rfd-msg-1"))).settled == 1

    assert payout["status"] == "paid"
    assert refund["status"] == "completed"
    ledger.assert_not_called()
    shop_told.assert_not_called()


async def test_lenco_unreachable_keeps_the_message_then_gives_up_after_a_day(
    service: FakeServiceClient, ledger: MagicMock
) -> None:
    payout, message = _payout(service), _message(service)
    lenco = MagicMock(query_transfer_status=AsyncMock(side_effect=ConnectionError()))

    stats = await _tick(service, lenco)
    assert (stats.waiting, stats.errors) == (1, 1)
    assert message["processed_at"] is None

    late = await _tick(service, lenco, NOW + timedelta(hours=25))
    assert late.needs_a_person == 1
    assert message["processed_at"]
    # Only the message is closed. The payout stays open for the retry job.
    assert payout["status"] == "processing"
    assert payout["resolve_snapshot"].get("held") is not True


async def test_calls_to_lenco_are_limited_per_tick(
    service: FakeServiceClient, ledger: MagicMock
) -> None:
    for number in range(LENCO_CALLS_PER_TICK + 2):
        _payout(service, f"pay-many-{number}")
        _message(service, f"pay-many-{number}")
    lenco = MagicMock(query_transfer_status=AsyncMock(side_effect=ConnectionError()))

    await _tick(service, lenco)
    assert lenco.query_transfer_status.await_count == LENCO_CALLS_PER_TICK
    # The ones already asked are paused, so the rest get their turn.
    await _tick(service, lenco, NOW + timedelta(minutes=1))
    assert lenco.query_transfer_status.await_count == LENCO_CALLS_PER_TICK + 2


async def test_messages_that_keep_failing_do_not_starve_a_newer_one(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    """A ledger error writes no pause, so the failing ones come back every tick."""
    for number in range(LENCO_CALLS_PER_TICK + 1):
        _payout(service, f"pay-bad-{number}")
        _message(service, f"pay-bad-{number}", age=timedelta(minutes=5))
    good = _payout(service)
    _message(service)
    ledger.side_effect = lambda **kw: (
        "txn" if kw["lenco_reference"] == REFERENCE else (_ for _ in ()).throw(RuntimeError())
    )

    async def answer(reference: str) -> ProviderResult:
        result: ProviderResult = _lenco(reference=reference).query_transfer_status.return_value
        return result

    lenco = MagicMock(query_transfer_status=answer)
    for minute in range(6):
        await _tick(service, lenco, NOW + timedelta(minutes=minute))
    assert good["status"] == "paid"


async def test_old_messages_are_not_closed_without_asking(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    for number in range(LENCO_CALLS_PER_TICK + 2):
        _payout(service, f"pay-old-{number}")
        _message(service, f"pay-old-{number}", age=timedelta(hours=30))

    async def answer(reference: str) -> ProviderResult:
        result: ProviderResult = _lenco(reference=reference).query_transfer_status.return_value
        return result

    stats = await _tick(service, MagicMock(query_transfer_status=answer))
    assert (stats.settled, stats.waiting, stats.needs_a_person) == (LENCO_CALLS_PER_TICK, 2, 0)


async def test_slow_lenco_is_cut_off(
    service: FakeServiceClient, ledger: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transfer_messages, "LENCO_ANSWER_SECONDS", 0.01)
    payout = _payout(service)
    _message(service)

    async def hang(_reference: str) -> None:
        await asyncio.sleep(30)

    stats = await _tick(service, MagicMock(query_transfer_status=hang))
    assert (stats.waiting, stats.errors) == (1, 1)
    # No pause on the payout: the retry job waits longer and must not be held back.
    assert "next_retry_at" not in payout["resolve_snapshot"]

    monkeypatch.setattr(transfer_messages, "START_NO_CALL_AFTER_SECONDS", 0.0)
    lenco = _lenco()
    assert (await _tick(service, lenco, NOW + timedelta(hours=1))).waiting == 1
    lenco.query_transfer_status.assert_not_awaited()


@pytest.mark.parametrize(("total", "slow"), [(3, {0, 1}), (20, {0, 1, 10, 11})])
async def test_slow_messages_do_not_starve_the_others(
    service: FakeServiceClient,
    ledger: MagicMock,
    shop_told: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    total: int,
    slow: set[int],
) -> None:
    """Two cut-off calls use up a tick, and a cut-off writes no pause."""
    seconds = 0.0
    monkeypatch.setattr(transfer_messages, "time", MagicMock(monotonic=lambda: seconds))
    payouts = [_payout(service, f"pay-slow-{n}") for n in range(total)]
    for n in range(total):
        _message(service, f"pay-slow-{n}", age=timedelta(minutes=60 - n))

    async def answer(reference: str) -> ProviderResult:
        nonlocal seconds
        if int(reference.rsplit("-", 1)[1]) in slow:
            seconds += transfer_messages.LENCO_ANSWER_SECONDS
            raise TimeoutError
        result: ProviderResult = _lenco(reference=reference).query_transfer_status.return_value
        return result

    for minute in range(30):
        await _tick(
            service, MagicMock(query_transfer_status=answer), NOW + timedelta(minutes=minute)
        )
    unpaid = {n for n, payout in enumerate(payouts) if payout["status"] != "paid"}
    assert unpaid == slow


async def test_message_waits_while_the_send_is_still_running(
    service: FakeServiceClient, ledger: MagicMock, shop_told: MagicMock
) -> None:
    payout = _payout(service)
    payout["resolve_snapshot"]["dispatch"] = {
        "state": "claimed",
        "owner": "sender",
        "claimed_at": (NOW - timedelta(minutes=1)).isoformat(),
    }
    _message(service)
    lenco = _lenco()

    assert (await _tick(service, lenco)).waiting == 1
    lenco.query_transfer_status.assert_not_awaited()
    # A sender that died leaves the claim behind. Then Lenco is asked.
    assert (await _tick(service, lenco, NOW + timedelta(minutes=11))).settled == 1
    assert payout["status"] == "paid"


async def test_paid_refund_payout_still_finishes_its_refund(service: FakeServiceClient) -> None:
    payout = _payout(service, "rfd-msg-2", status="paid")
    payout["resolve_snapshot"]["kind"] = "customer_refund"
    message = _message(service, "rfd-msg-2")

    with (
        patch.object(
            transfer_messages, "_notify_customer_refund_paid", side_effect=[RuntimeError(), None]
        ) as finish,
        patch.object(transfer_messages, "complete_refund_from_provider_payout", return_value=True),
    ):
        assert (await _tick(service, _lenco())).waiting == 1
        assert message["processed_at"] is None
        assert (await _tick(service, _lenco())).settled == 1
    assert finish.call_count == 2
    assert message["processed_at"]


async def test_drain_leaves_a_payout_message_and_closes_an_unknown_one(
    service: FakeServiceClient,
) -> None:
    _payout(service)
    ours, unknown = _message(service), _message(service, "pay-nobody")

    drain_pending_webhook_events(service)

    assert ours["processed_at"] is None
    assert unknown["quarantine_reason"] == "unknown_merchant_reference"


@pytest.mark.parametrize("off", ["", "false", "staging"])
async def test_switched_off_behaves_as_before(
    service: FakeServiceClient, monkeypatch: pytest.MonkeyPatch, off: str
) -> None:
    if off == "staging":
        monkeypatch.setenv("ENV", "staging")
        monkeypatch.delenv("STAGING_ALLOW_PAYOUTS", raising=False)
    else:
        monkeypatch.setenv(TRANSFER_MESSAGES_ENV, off)
    payout, message = _payout(service), _message(service)
    lenco = _lenco()

    assert await _tick(service, lenco) == TransferMessageStats()
    drain_pending_webhook_events(service)

    lenco.query_transfer_status.assert_not_awaited()
    assert payout["status"] == "processing"
    assert message["quarantine_reason"] == "unknown_merchant_reference"


@pytest.mark.parametrize(
    "outcome", [ProviderOutcome.PENDING, ProviderOutcome.FAILED, ProviderOutcome.NOT_FOUND]
)
async def test_slower_answer_cannot_undo_a_paid_payout(
    service: FakeServiceClient, shop_told: MagicMock, outcome: ProviderOutcome
) -> None:
    """Another run marks the payout paid while this one is still waiting for Lenco."""
    payout = _payout(service)
    seen = dict(payout)
    answer = _lenco(outcome).query_transfer_status.return_value

    async def paid_meanwhile(_reference: str) -> ProviderResult:
        payout["status"] = "paid"
        return answer

    result = await retry_payout_row(
        service,
        seen,
        query_transfer_status=MagicMock(query_transfer_status=paid_meanwhile),
        initiate_momo_payout=AsyncMock(),
        initiate_bank_payout=AsyncMock(),
        now=NOW,
    )

    assert result == "skipped"
    assert payout["status"] == "paid"
    assert payout["resolve_snapshot"].get("held") is not True
    shop_told.assert_not_called()


@pytest.mark.parametrize("outcome", [ProviderOutcome.PENDING, None])
async def test_slower_answer_cannot_take_off_a_hold(
    service: FakeServiceClient, shop_told: MagicMock, outcome: ProviderOutcome | None
) -> None:
    payout = _payout(service)
    seen = dict(payout)
    held = {**payout["resolve_snapshot"], "held": True, "dispatch": {"state": "manual_review"}}

    async def held_meanwhile(_reference: str) -> ProviderResult:
        payout["resolve_snapshot"] = held
        if outcome is None:
            raise TimeoutError
        result: ProviderResult = _lenco(outcome).query_transfer_status.return_value
        return result

    try:
        await retry_payout_row(
            service,
            seen,
            query_transfer_status=MagicMock(query_transfer_status=held_meanwhile),
            initiate_momo_payout=AsyncMock(),
            initiate_bank_payout=AsyncMock(),
            now=NOW,
        )
    except TimeoutError:
        assert outcome is None
    assert payout["resolve_snapshot"] == held


async def test_paid_refund_payout_without_its_refund_goes_to_a_person(
    service: FakeServiceClient,
) -> None:
    payout = _payout(service, "rfd-msg-3", status="paid")
    payout["resolve_snapshot"]["kind"] = "customer_refund"
    message = _message(service, "rfd-msg-3")

    assert (await _tick(service, _lenco())).needs_a_person == 1
    assert message["processed_at"]


def _drain_tick(client: Any) -> Any:
    return client.post(
        "/internal/reconciliation/webhook-drain-tick",
        headers={"X-Internal-Token": "dev-internal-reconciliation"},
    )


def test_tick_reports_payouts_only_when_on(
    client: Any, service: FakeServiceClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = {"scanned": 0, "applied": 0, "skipped": 0, "errors": 0}
    with patch("app.deps.get_supabase_client", side_effect=lambda: iter([service])):
        assert _drain_tick(client).json() == {
            **base,
            "payouts_settled": 0,
            "payouts_waiting": 0,
            "payouts_need_a_person": 0,
        }
        with patch(
            "app.routers.internal_reconciliation.settle_transfer_messages",
            new=AsyncMock(side_effect=RuntimeError("down")),
        ):
            failed = _drain_tick(client)
        assert failed.status_code == 200
        assert failed.json() == {**base, "errors": 1}
        monkeypatch.delenv(TRANSFER_MESSAGES_ENV)
        assert _drain_tick(client).json() == base
