"""Finish a sent payout when Lenco tells us about its transfer.

Lenco sends ``transfer.successful`` / ``transfer.failed`` for shop payouts and for refund
payouts. They used to be filed as "unknown reference", so only the payout retry job ever
marked a payout paid.

A message is a reason to ASK, never proof. The payout is matched by its own reference, Lenco
is asked for the transfer's status, and the payout changes only through the retry job's path
(``retry_payout_row``): same amount, account and destination checks, same ledger keys. This
module can never send money: a payout that was never sent is refused, and the two send
functions it passes on only raise.

Off unless ``LENCO_TRANSFER_MESSAGES_ENABLED`` is set. It does not need ``PAYOUTS_ENABLED``:
money that already left must still be recorded after payouts are switched off again.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final, NoReturn

from app.core.env_guards import payouts_suppressed
from app.services.payments.webhook_verify import (
    WEBHOOK_VERIFICATION_VERSION,
    canonical_payload_sha256,
)
from app.services.payouts.obligation import PayoutObservationMismatch
from app.services.payouts.retry import (
    TransferStatusQuerier,
    _has_never_sent_provenance,
    _next_retry_at,
    _notify_customer_refund_paid,
    retry_payout_row,
)
from app.services.refunds.state import complete_refund_from_provider_payout

logger = logging.getLogger(__name__)

TRANSFER_MESSAGES_ENV: Final = "LENCO_TRANSFER_MESSAGES_ENABLED"
TRANSFER_EVENTS: Final = ("transfer.successful", "transfer.failed")
# Read wide, ask little: messages that are waiting out a pause must not hide newer ones,
# and each one asked about is a call to Lenco, so a tick stays short.
MESSAGE_SCAN_LIMIT: Final = 200
LENCO_CALLS_PER_TICK: Final = 10
# The caller stops waiting after 30 seconds, and this runs after the customer payments.
LENCO_ANSWER_SECONDS: Final = 8.0
START_NO_CALL_AFTER_SECONDS: Final = 12.0
# While our own send is still running, its result is the sender's to write.
SEND_IN_PROGRESS: Final = timedelta(minutes=10)
# A message still unanswered after this long is closed and staff are alerted. The payout
# itself stays open, so the retry job can still finish it.
GIVE_UP_AFTER: Final = timedelta(hours=24)
_TRUTHY: Final = frozenset({"1", "true", "yes", "on"})
_PAYOUT_COLUMNS: Final = (
    "id, vendor_id, amount_ngwee, rail, lenco_reference, status, resolve_snapshot"
)


@dataclass
class TransferMessageStats:
    settled: int = 0
    waiting: int = 0
    needs_a_person: int = 0
    errors: int = 0


def transfer_messages_enabled() -> bool:
    if os.environ.get(TRANSFER_MESSAGES_ENV, "").strip().lower() not in _TRUTHY:
        return False
    return not payouts_suppressed()


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _payout_by_reference(service_client: Any, reference: str) -> dict[str, Any] | None:
    rows = _rows(
        service_client.client.table("payouts")
        .select(_PAYOUT_COLUMNS)
        .eq("lenco_reference", reference)
        .limit(1)
        .execute()
    )
    return rows[0] if rows else None


def is_waiting_payout_message(service_client: Any, event: str, reference: str) -> bool:
    """True when ``settle_transfer_messages`` will take this message."""
    return (
        transfer_messages_enabled()
        and event in TRANSFER_EVENTS
        and _payout_by_reference(service_client, reference) is not None
    )


def _reference_if_trusted(row: dict[str, Any]) -> str | None:
    """The merchant reference, only from a row that still matches its signature proof."""
    raw = row.get("raw")
    if (
        not isinstance(raw, dict)
        or row.get("signature_valid") is not True
        or row.get("verification_version") != WEBHOOK_VERIFICATION_VERSION
        or not isinstance(row.get("verified_at"), str)
        or row.get("payload_sha256") != canonical_payload_sha256(raw)
    ):
        return None
    data = raw.get("data")
    reference = data.get("reference") if isinstance(data, dict) else None
    return reference if isinstance(reference, str) and reference else None


def _older_than(value: Any, age: timedelta, now: datetime) -> bool:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return now - moment > age


def _send_in_progress(snapshot: dict[str, Any], now: datetime) -> bool:
    dispatch = snapshot.get("dispatch")
    if not isinstance(dispatch, dict) or dispatch.get("state") != "claimed":
        return False
    claimed_at = dispatch.get("claimed_at")
    return isinstance(claimed_at, str) and not _older_than(claimed_at, SEND_IN_PROGRESS, now)


def _close(service_client: Any, row: dict[str, Any], now: datetime) -> None:
    service_client.client.table("webhook_events").update({"processed_at": now.isoformat()}).eq(
        "id", str(row["id"])
    ).execute()


async def _never_send(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise RuntimeError("a transfer message must never send money")


def _lenco_status_client() -> TransferStatusQuerier:
    from app.routers.internal_payouts import _lenco_adapters

    client: TransferStatusQuerier = _lenco_adapters()[1]
    return client


def _finish_paid(service_client: Any, event: str, payout: dict[str, Any]) -> str:
    if event == "transfer.failed":
        # We recorded this money as sent. "Failed" now means it may have come back.
        return "person"
    snapshot = payout.get("resolve_snapshot")
    if isinstance(snapshot, dict) and snapshot.get("kind") == "customer_refund":
        # An earlier run may have stopped between the payout and its refund. Repeating is safe.
        _notify_customer_refund_paid(
            service_client, payout_id=str(payout["id"]), provider_status="successful"
        )
        # True when the refund is completed. It is not when no refund in progress is linked.
        if not complete_refund_from_provider_payout(service_client, payout_id=str(payout["id"])):
            return "person"
    return "settled"


def _answer_without_lenco(payout: dict[str, Any], now: datetime) -> str | None:
    """``settled`` | ``waiting`` | ``person``, or ``None`` when Lenco has to be asked."""
    snapshot = payout.get("resolve_snapshot")
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    if (
        payout.get("status") not in {"pending", "processing"}
        or snapshot.get("held") is True
        or _has_never_sent_provenance(snapshot)
    ):
        return "person"
    next_retry = _next_retry_at(snapshot)
    paused = next_retry is not None and now < next_retry
    return "waiting" if paused or _send_in_progress(snapshot, now) else None


@dataclass
class _GivenAnswer:
    """Hands an answer Lenco already gave (or its error) to the retry path."""

    answer: Any = None
    error: Exception | None = None

    async def query_transfer_status(self, _reference: str) -> Any:
        if self.error is not None:
            raise self.error
        return self.answer


async def _ask_lenco(
    service_client: Any,
    payout: dict[str, Any],
    querier: TransferStatusQuerier | None,
    now: datetime,
) -> str:
    """Same three answers. May raise when Lenco cannot be asked."""
    lenco = querier or _lenco_status_client()
    try:
        answer = _GivenAnswer(
            await asyncio.wait_for(
                lenco.query_transfer_status(str(payout["lenco_reference"])), LENCO_ANSWER_SECONDS
            )
        )
    except TimeoutError:
        # Our own short limit. Write nothing: a pause on the payout would also stop the retry
        # job, which waits longer for the same answer.
        raise
    except Exception as exc:
        answer = _GivenAnswer(error=exc)
    try:
        outcome = await retry_payout_row(
            service_client,
            payout,
            query_transfer_status=answer,
            initiate_momo_payout=_never_send,
            initiate_bank_payout=_never_send,
            now=now,
        )
    except PayoutObservationMismatch:
        return "person"  # already held by the retry path
    if outcome == "completed":
        return _finish_paid(service_client, "transfer.successful", payout)
    return "person" if outcome == "manual" else "waiting"


async def settle_transfer_messages(
    service_client: Any,
    *,
    query_transfer_status: TransferStatusQuerier | None = None,
    now: datetime | None = None,
) -> TransferMessageStats:
    """Take the waiting transfer messages and finish their payouts."""
    stats = TransferMessageStats()
    if not transfer_messages_enabled():
        return stats
    clock = now or datetime.now(UTC)
    messages = _rows(
        service_client.client.table("webhook_events")
        .select(
            "id, raw, signature_valid, verification_version, payload_sha256, verified_at, "
            "created_at"
        )
        .eq("provider", "lenco")
        .is_("processed_at", "null")
        .in_("raw->>event", list(TRANSFER_EVENTS))
        .order("created_at", desc=False)
        .limit(MESSAGE_SCAN_LIMIT)
        .execute()
    )
    if len(messages) > LENCO_CALLS_PER_TICK:
        # Start further along each minute, so messages that keep failing cannot use every call.
        start = int(clock.timestamp() // 60) * LENCO_CALLS_PER_TICK % len(messages)
        messages = messages[start:] + messages[:start]
    calls_left = LENCO_CALLS_PER_TICK
    started = time.monotonic()
    for row in messages:
        # Untrusted rows and unknown references belong to the ordinary drain.
        reference = _reference_if_trusted(row)
        payout = _payout_by_reference(service_client, reference) if reference else None
        if payout is None:
            continue
        details = {"payout_id": str(payout["id"]), "webhook_event_id": str(row["id"])}
        event = str(row["raw"].get("event"))
        attempted = False
        try:
            if payout.get("status") == "paid":
                attempted = True
                result = _finish_paid(service_client, event, payout)
            else:
                result = _answer_without_lenco(payout, clock) or ""
            if not result:
                time_left = time.monotonic() - started < START_NO_CALL_AFTER_SECONDS
                if calls_left and time_left:
                    calls_left -= 1
                    attempted = True
                    result = await _ask_lenco(service_client, payout, query_transfer_status, clock)
                else:
                    result = "waiting"
        except Exception as exc:
            stats.errors += 1
            logger.warning(
                "transfer message: the payout could not be finished yet",
                extra={**details, "error_type": type(exc).__name__},
            )
            result = "waiting"
        # Never give up on a message in a tick that did not try it.
        if result == "waiting" and not (
            attempted and _older_than(row.get("created_at"), GIVE_UP_AFTER, clock)
        ):
            stats.waiting += 1
            continue
        if result == "settled":
            stats.settled += 1
        else:
            stats.needs_a_person += 1
            logger.error(
                "transfer message: this payout needs a person",
                extra={"alert": "payout_transfer_needs_review", **details},
            )
        _close(service_client, row, clock)
    return stats
