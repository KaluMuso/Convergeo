"""Refund state machine — provider-authoritative completion (REFUND-PROVIDER-AUTHORITY).

Ledger drains at decision time; customer MoMo delivery is confirmed only when Lenco
reports the linked ``rfd-*`` transfer successful (payout sweeper / status re-query).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol, cast

from app.errors import AppError
from app.services.ledger.engine import LedgerError, post_transaction
from app.services.ledger.templates import AccountRef, LedgerTemplate, PostingLeg
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.payments.state import SYSTEM_ACTOR_ID
from app.services.refunds.constants import (
    AWAITING_PROVIDER_STATUSES,
    LATE_COLLECTION_SOURCE_PREFIX,
)

REFUND_AUDIT_ACTION = "refund.transition"

# Ledger kinds execute_refund posts at decision time (refund_lane1/2 pre-release,
# clawback post-release). A definitive provider failure reverses exactly these.
REVERSIBLE_REFUND_KINDS = ("refund_lane1", "refund_lane2", "clawback", "late_collection_refund")
DEFINITIVE_FAILURE_REASON = "provider_failed"


class RefundStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    AWAITING_PAYOUT = "awaiting_payout"
    NEEDS_DESTINATION = "needs_destination"
    MANUAL_REVIEW = "manual_review"
    COMPLETED = "completed"
    FAILED = "failed"


class RefundEvent(StrEnum):
    PAYOUT_QUEUED = "payout_queued"
    PROVIDER_PAID = "provider_paid"
    PROVIDER_FAILED = "provider_failed"


class RefundFinish(StrEnum):
    """What one attempt to complete a paid refund did."""

    FINISHED = "finished"
    ALREADY_DONE = "already_done"
    DECLINED = "declined"


@dataclass(frozen=True, slots=True)
class PayoutLink:
    """The payout a refund waits for, and the refund's breakdown with it filled in."""

    payout_ref: str
    breakdown: dict[str, Any]


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [cast(dict[str, Any], row) for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return cast(dict[str, Any], data)
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return cast(dict[str, Any], first)
    return None


def _write_audit(
    service_client: ServiceRoleClient,
    *,
    refund_id: str,
    event: RefundEvent,
    before_status: str,
    after_status: str,
    detail: dict[str, Any] | None = None,
) -> None:
    payload = {
        "refund_id": refund_id,
        "event": event.value,
        "from_status": before_status,
        "to_status": after_status,
    }
    if detail:
        payload.update(detail)
    service_client.client.table("audit_log").insert(
        {
            "actor": SYSTEM_ACTOR_ID,
            "action": REFUND_AUDIT_ACTION,
            "entity_type": "refund",
            "entity_id": refund_id,
            "before": {"status": before_status},
            "after": payload,
        }
    ).execute()


def _move_refund_with_audit(
    *,
    refund_id: str,
    event: RefundEvent,
    before_status: str,
    after_status: str,
    detail: dict[str, Any],
    link: PayoutLink | None = None,
) -> bool:
    """Move one refund and write its audit row in one statement; ``True`` for the winner.

    The status the caller read is part of the UPDATE, and the audit row is made from the
    row that UPDATE returns. So of two workers that read the same status only one moves the
    refund, only that one is audited, and if the audit row can't be written the refund does
    not move either. ``link`` notes the payout on the refund in the same step.
    """
    after = {
        "refund_id": refund_id,
        "event": event.value,
        "from_status": before_status,
        "to_status": after_status,
        **detail,
    }
    changes = f"status = {sql_literal(after_status)}"
    if link is not None:
        changes += (
            f", payout_ref = {sql_literal(link.payout_ref)}::uuid"
            f", breakdown = {sql_literal(json.dumps(link.breakdown))}::jsonb"
        )
    result = run_sql_script(
        f"""
WITH moved AS (
  UPDATE public.refunds SET {changes}
  WHERE id = {sql_literal(refund_id)}::uuid AND status = {sql_literal(before_status)}
  RETURNING id
), audited AS (
  INSERT INTO public.audit_log (actor, action, entity_type, entity_id, before, after)
  SELECT {sql_literal(SYSTEM_ACTOR_ID)}::uuid, {sql_literal(REFUND_AUDIT_ACTION)}, 'refund',
         moved.id, {sql_literal(json.dumps({"status": before_status}))}::jsonb,
         {sql_literal(json.dumps(after))}::jsonb
  FROM moved
  RETURNING id
)
SELECT count(*)::text FROM audited;
"""
    )
    if not result.ok or not result.rows:
        raise RuntimeError(f"refund transition failed: {result.error}")
    return result.rows[-1].strip() == "1"


def _load_refund_row(service_client: ServiceRoleClient, refund_id: str) -> dict[str, Any] | None:
    response = (
        service_client.client.table("refunds")
        .select("id, order_id, status, payout_ref, breakdown, source_key")
        .eq("id", refund_id)
        .maybe_single()
        .execute()
    )
    return _single_row(response)


def _find_refund_by_payout_ref(
    service_client: ServiceRoleClient, payout_id: str
) -> dict[str, Any] | None:
    response = (
        service_client.client.table("refunds")
        .select("id, order_id, status, payout_ref, breakdown")
        .eq("payout_ref", payout_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    return rows[0] if rows else None


def mark_refund_awaiting_payout(
    service_client: ServiceRoleClient,
    *,
    refund_id: str,
    payout_ref: str,
    breakdown: dict[str, Any],
) -> bool:
    """Transition processing → awaiting_payout after ledger + pending payout row.

    ``True`` only when this call made the move, so a caller can count it.
    """
    row = _load_refund_row(service_client, refund_id)
    if row is None:
        raise AppError("refund_not_found", "Refund not found", 404, {"refund_id": refund_id})

    current = str(row.get("status") or "")
    if current == RefundStatus.COMPLETED.value:
        return False
    if current == RefundStatus.AWAITING_PAYOUT.value:
        return False
    if current not in {RefundStatus.PROCESSING.value, RefundStatus.PENDING.value}:
        raise AppError(
            "refund_invalid_transition",
            f"Cannot queue payout from status {current}",
            409,
            {"refund_id": refund_id, "status": current},
        )

    if _move_refund_with_audit(
        refund_id=refund_id,
        event=RefundEvent.PAYOUT_QUEUED,
        before_status=current,
        after_status=RefundStatus.AWAITING_PAYOUT.value,
        detail={"payout_ref": payout_ref},
        link=PayoutLink(payout_ref=payout_ref, breakdown=breakdown),
    ):
        return True
    # Another run moved it after the read above. Linked or finished already is fine; any
    # other status means this payout must not be noted as waiting.
    settled = str((_load_refund_row(service_client, refund_id) or {}).get("status") or "")
    if settled == RefundStatus.COMPLETED.value or settled in AWAITING_PROVIDER_STATUSES:
        return False
    raise AppError(
        "refund_invalid_transition",
        f"Cannot queue payout from status {settled}",
        409,
        {"refund_id": refund_id, "status": settled},
    )


def finish_refund_from_provider_payout(
    service_client: ServiceRoleClient,
    *,
    payout_id: str,
    provider_status: str | None = None,
) -> RefundFinish:
    """Mark the refund completed when Lenco confirms the customer payout.

    Says what this call did, so a caller can count only the refunds it finished itself.
    """
    refund = _find_refund_by_payout_ref(service_client, payout_id)
    if refund is None:
        return RefundFinish.DECLINED

    refund_id = str(refund["id"])
    current = str(refund.get("status") or "")
    if current == RefundStatus.COMPLETED.value:
        return RefundFinish.ALREADY_DONE
    if current not in AWAITING_PROVIDER_STATUSES:
        return RefundFinish.DECLINED

    if _move_refund_with_audit(
        refund_id=refund_id,
        event=RefundEvent.PROVIDER_PAID,
        before_status=current,
        after_status=RefundStatus.COMPLETED.value,
        detail={"payout_ref": payout_id, "provider_status": provider_status},
    ):
        return RefundFinish.FINISHED
    # Another worker moved it after the read above: report what it is now.
    row = _load_refund_row(service_client, refund_id)
    if row is not None and str(row.get("status") or "") == RefundStatus.COMPLETED.value:
        return RefundFinish.ALREADY_DONE
    return RefundFinish.DECLINED


def complete_refund_from_provider_payout(
    service_client: ServiceRoleClient,
    *,
    payout_id: str,
    provider_status: str | None = None,
) -> bool:
    """``True`` when the refund is completed, by this call or an earlier one."""
    outcome = finish_refund_from_provider_payout(
        service_client, payout_id=payout_id, provider_status=provider_status
    )
    return outcome is not RefundFinish.DECLINED


def refund_reversal_idempotency_key(transaction_id: str) -> str:
    return f"refund-reversal-{transaction_id}"


def _load_refund_postings(refund_id: str) -> dict[str, list[PostingLeg]]:
    """Original refund-decision postings for ``refund_id`` grouped by transaction."""
    refund_sql = sql_literal(refund_id) + "::uuid"
    kinds_sql = ", ".join(sql_literal(k) for k in REVERSIBLE_REFUND_KINDS)
    script = f"""
SELECT lt.id::text, la.kind, coalesce(la.vendor_id::text, ''), lp.amount_ngwee::text
FROM public.ledger_transactions lt
JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
JOIN public.ledger_accounts la ON la.id = lp.account_id
WHERE lt.refund_id = {refund_sql}
  AND lt.kind IN ({kinds_sql})
ORDER BY lt.created_at ASC, lt.id ASC, lp.amount_ngwee DESC;
"""
    result = run_sql_script(script)
    if not result.ok:
        raise LedgerError(f"refund posting lookup failed: {result.error}")
    grouped: dict[str, list[PostingLeg]] = {}
    for raw in result.rows:
        parts = raw.split("|")
        if len(parts) != 4:
            raise LedgerError("refund posting lookup returned malformed row")
        txn_id, kind, vendor_id, amount = parts
        grouped.setdefault(txn_id, []).append(
            PostingLeg(AccountRef(kind, vendor_id or None), int(amount))
        )
    return grouped


def reverse_refund_ledger(*, refund_id: str, order_id: str | None) -> list[str]:
    """Post a compensating ``refund_reversal`` for every refund-decision posting.

    Idempotent per original transaction (``refund-reversal-{txn_id}``), so retried
    failure notifications never double-reverse. Returns the reversal txn ids.
    """
    reversal_ids: list[str] = []
    for txn_id, legs in _load_refund_postings(refund_id).items():
        posted = post_transaction(
            idempotency_key=refund_reversal_idempotency_key(txn_id),
            template=LedgerTemplate.REFUND_REVERSAL,
            order_id=order_id,
            refund_id=refund_id,
            original_legs=tuple(legs),
        )
        reversal_ids.append(posted.id)
    return reversal_ids


def _reopen_late_collection_exception(
    service_client: ServiceRoleClient, refund: dict[str, Any]
) -> None:
    """A failed late-collection payout puts the cash back in suspense: reopen it.

    The exception is resolved when the refund is queued, before Lenco confirms. If
    the payout then fails, the money is parked again, so the exception must be open
    for ops (the sweep then reports it as manual review; it never auto-mints a
    second refund for the same payment).
    """
    source_key = refund.get("source_key")
    if not isinstance(source_key, str) or not source_key.startswith(LATE_COLLECTION_SOURCE_PREFIX):
        return
    payment_id = source_key[len(LATE_COLLECTION_SOURCE_PREFIX) :]
    service_client.client.table("payment_collection_exceptions").update({"resolved_at": None}).eq(
        "payment_id", payment_id
    ).execute()


def fail_refund_from_provider_payout(
    service_client: ServiceRoleClient,
    *,
    payout_id: str,
    reason: str,
    provider_status: str | None = None,
    dead_lettered: bool = False,
    definitive: bool | None = None,
) -> bool:
    """Mark refund failed when the customer payout cannot be delivered.

    On a definitive provider failure the refund-decision ledger legs are reversed
    (``refund_reversal``) so escrow / vendor_payable / platform_cash match reality:
    the customer was not paid. Ops can then re-execute the refund with a new key.
    """
    refund = _find_refund_by_payout_ref(service_client, payout_id)
    if refund is None:
        return False

    refund_id = str(refund["id"])
    current = str(refund.get("status") or "")
    order_id_raw = refund.get("order_id")
    order_id = str(order_id_raw) if order_id_raw else None
    # C5: only a provider-confirmed failure is definitive (no money left Lenco).
    # Exhausted retries after send exceptions are ambiguous — the transfer may
    # have gone through — so those are left for manual reconciliation.
    is_definitive = definitive if definitive is not None else reason == DEFINITIVE_FAILURE_REASON
    if current == RefundStatus.FAILED.value:
        if is_definitive:
            # Re-delivery of a failure notice: make sure the reversal landed
            # (idempotent) — covers a crash between reversal and status write.
            reverse_refund_ledger(refund_id=refund_id, order_id=order_id)
        return True
    if current == RefundStatus.COMPLETED.value:
        return False
    if current not in AWAITING_PROVIDER_STATUSES:
        return False

    raw_breakdown = refund.get("breakdown")
    breakdown: dict[str, Any] = dict(raw_breakdown) if isinstance(raw_breakdown, dict) else {}
    breakdown["provider_failure_reason"] = reason
    if provider_status:
        breakdown["provider_status"] = provider_status
    if dead_lettered:
        breakdown["dead_lettered"] = True

    # Reverse BEFORE the status write so a failure here leaves the refund in its
    # awaiting state (retryable) instead of FAILED with escrow still drained.
    reversal_ids: list[str] = []
    if is_definitive:
        reversal_ids = reverse_refund_ledger(refund_id=refund_id, order_id=order_id)
        breakdown["ledger_reversal_transaction_ids"] = reversal_ids
    else:
        breakdown["ledger_reversal"] = "manual_review_ambiguous_failure"

    service_client.client.table("refunds").update(
        {"status": RefundStatus.FAILED.value, "breakdown": breakdown}
    ).eq("id", refund_id).execute()
    _reopen_late_collection_exception(service_client, refund)
    _write_audit(
        service_client,
        refund_id=refund_id,
        event=RefundEvent.PROVIDER_FAILED,
        before_status=current,
        after_status=RefundStatus.FAILED.value,
        detail={
            "payout_ref": payout_id,
            "reason": reason,
            "provider_status": provider_status,
            "dead_lettered": dead_lettered,
            "ledger_reversal_transaction_ids": reversal_ids,
        },
    )
    return True


def refund_provider_complete(order_id: str) -> bool:
    """True when at least one refund for the order reached provider-paid completion."""
    order_sql = sql_literal(order_id) + "::uuid"
    script = f"""
SELECT count(*)::text
FROM public.refunds
WHERE order_id = {order_sql}
  AND status = 'completed';
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return False
    return int(result.rows[0]) > 0


def refund_awaiting_provider(order_id: str) -> bool:
    """True when a refund is in-flight waiting on Lenco customer payout."""
    statuses_sql = ", ".join(sql_literal(status) for status in sorted(AWAITING_PROVIDER_STATUSES))
    order_sql = sql_literal(order_id) + "::uuid"
    script = f"""
SELECT count(*)::text
FROM public.refunds
WHERE order_id = {order_sql}
  AND status IN ({statuses_sql});
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return False
    return int(result.rows[0]) > 0
