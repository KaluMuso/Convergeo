"""Cancel a Mobile Money attempt nobody answered, after Lenco confirms nothing was collected.

A prompt that never reaches the buyer (wrong network, phone off, USSD down) leaves the
attempt ``initiated``. Two callers close that attempt, both through this one function:

* the buyer's "Cancel and try again" (after ~60s), and
* the ``/internal/order-jobs/cancel-unanswered`` job (attempts older than 30 minutes).

Pay-later: closing the attempt does NOT cancel the order. It stays ``placed`` ("Awaiting
payment", stock and coupon still reserved) until the unpaid-order window
(``unpaid_order_window_minutes``) runs out, and the buyer can pay again with the same order.

Lenco has no cancel-collection API, so the safety rule is: ask Lenco for the reference
first. Collected (or Lenco unreachable) means nothing is closed. If the buyer approves the
old prompt afterwards, the late collection is recorded as a ``payment_cancelled`` exception
and refunded to the paying number by the late-collection path; it never reaches a vendor.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.errors import AppError
from app.services.orders.state import ActorRole
from app.services.payments.base import (
    ProviderOutcome,
    QueryStatusRequest,
    QueryStatusResult,
)
from app.services.payments.state import PaymentStatus, ServiceRoleClient, apply_payment_status

logger = logging.getLogger(__name__)

WAITING = (
    PaymentStatus.INITIATED.value,
    PaymentStatus.USSD_PUSHED.value,
    PaymentStatus.PAY_OFFLINE.value,
)
#: Only Mobile Money prompts qualify: a card attempt lives in Lenco's hosted widget.
MOMO_RAILS = ("mtn", "airtel")
#: Buyer may cancel an unanswered prompt after this long.
BUYER_MIN_AGE_SECONDS = 60
#: The job cancels attempts unanswered for this long.
JOB_MIN_AGE_SECONDS = 30 * 60

CANCEL_NOTE = "Unanswered Mobile Money prompt cancelled; Lenco confirmed nothing collected"

QueryStatus = Callable[[QueryStatusRequest], Awaitable[QueryStatusResult]]


class UnansweredOutcome(StrEnum):
    CANCELLED = "cancelled"
    #: Lenco reports the money was collected (or is being): nothing is cancelled.
    COLLECTED = "collected"
    #: Lenco could not be asked: nothing is cancelled.
    UNVERIFIED = "unverified"
    #: No unanswered attempt, or it is too young.
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True, slots=True)
class _Attempt:
    id: str
    reference: str
    created_at: datetime


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return [data] if isinstance(data, dict) else []


def _parse(value: object) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _waiting_attempts(service: ServiceRoleClient, checkout_group_id: str) -> list[_Attempt]:
    response = (
        service.client.table("payments")
        .select("id, lenco_reference, created_at, status")
        .eq("checkout_group_id", checkout_group_id)
        .in_("rail", list(MOMO_RAILS))
        .in_("status", list(WAITING))
        .execute()
    )
    return [
        _Attempt(str(r["id"]), str(r["lenco_reference"]), _parse(r["created_at"]))
        for r in _rows(response)
    ]


async def cancel_unanswered_attempt(
    service: ServiceRoleClient,
    *,
    checkout_group_id: str,
    actor_role: ActorRole,
    actor_id: str,
    min_age_seconds: int,
    query_status: QueryStatus,
    now: datetime | None = None,
) -> UnansweredOutcome:
    attempts = _waiting_attempts(service, checkout_group_id)
    current = now or datetime.now(UTC)
    if not attempts:
        return UnansweredOutcome.NOT_APPLICABLE
    if any(
        (current - attempt.created_at).total_seconds() < min_age_seconds for attempt in attempts
    ):
        return UnansweredOutcome.NOT_APPLICABLE

    for attempt in attempts:
        try:
            result = await query_status(QueryStatusRequest(reference=attempt.reference))
        except Exception:
            logger.warning("unanswered.lenco_query_failed", exc_info=True)
            return UnansweredOutcome.UNVERIFIED
        if result.requested_reference not in (None, attempt.reference):
            return UnansweredOutcome.UNVERIFIED
        if result.outcome == ProviderOutcome.SUCCESSFUL:
            # Real money: leave it to the webhook / sweeper reconciliation.
            return UnansweredOutcome.COLLECTED
        if result.outcome is None:
            return UnansweredOutcome.UNVERIFIED
        if result.outcome == ProviderOutcome.PENDING:
            # Prompt may still be live. A later approval is refunded by the late-collection path.
            logger.info("unanswered.cancelling_pending", extra={"payment_id": attempt.id})

    for attempt in attempts:
        try:
            apply_payment_status(
                service,
                payment_id=attempt.id,
                incoming_status=PaymentStatus.CANCELLED,
                actor_id=actor_id,
                note=CANCEL_NOTE,
            )
        except AppError:
            # The attempt moved concurrently (e.g. webhook success): do not touch the order.
            logger.warning("unanswered.payment_not_cancelled", extra={"payment_id": attempt.id})
            return UnansweredOutcome.UNVERIFIED
    return UnansweredOutcome.CANCELLED
