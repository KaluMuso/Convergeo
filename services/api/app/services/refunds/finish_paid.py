"""Finish refunds whose payout is already paid.

The payout row is marked ``paid`` first and the refund ``completed`` second. When the
second step fails, or the payout is confirmed before the refund says it is waiting, the
buyer has the money but the refund waits for ever: a paid payout is never looked at again.


A refund can also lose sight of its payout: the payout row is saved, then the process dies
before the refund notes which payout is its own. The payout is sent all the same, but its
result finds no refund to finish. The payout does note its refund, so the link is put back
from there, and the refund is again like any other: finished once its payout is paid, or
waiting next to a payout that is held for a person.

Nothing here sends money, posts to the ledger or asks the provider.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from app.services.db import run_sql_script
from app.services.orders.audit import sql_literal
from app.services.payouts.retry import _notify_customer_refund_paid
from app.services.refunds.state import (
    REVERSIBLE_REFUND_KINDS,
    RefundFinish,
    mark_refund_awaiting_payout,
)

logger = logging.getLogger(__name__)

FINISH_LIMIT = 50
# Far longer than a request runs, so nobody is still working on the refund.
RELINK_AFTER_MINUTES = 15


def refunds_with_a_lost_payout(limit: int = FINISH_LIMIT) -> list[dict[str, Any]]:
    """Refunds with no payout noted, whose one payout notes them, oldest first.

    A payout that Lenco refused stays ``processing`` and held, so it is linked too. Left for a
    person: a payout marked ``failed``, one for another amount or shop, more than one payout
    for the refund, and a refund with no ledger entry.
    """
    kinds = ", ".join(sql_literal(kind) for kind in REVERSIBLE_REFUND_KINDS)
    result = run_sql_script(
        f"""
SELECT json_build_object(
  'refund_id', r.id, 'payout_id', p.id, 'lenco_reference', p.lenco_reference,
  'breakdown', r.breakdown, 'ledger_transaction_ids', booked.ids
)::text
FROM public.refunds r
JOIN public.orders o ON o.id = r.order_id
JOIN public.payouts p ON p.resolve_snapshot->>'refund_id' = r.id::text
CROSS JOIN LATERAL (
  SELECT json_agg(t.id ORDER BY t.created_at, t.id) AS ids
  FROM public.ledger_transactions t
  WHERE t.refund_id = r.id AND t.kind IN ({kinds})
) booked
WHERE r.status = 'processing'
  AND r.payout_ref IS NULL
  AND r.updated_at < now() - interval '{RELINK_AFTER_MINUTES} minutes'
  AND p.resolve_snapshot->>'kind' = 'customer_refund'
  AND p.status IN ('pending', 'processing', 'paid')
  AND p.amount_ngwee = r.amount_ngwee
  AND p.vendor_id = o.vendor_id
  AND booked.ids IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM public.payouts other
    WHERE other.resolve_snapshot->>'refund_id' = r.id::text AND other.id <> p.id
  )
  AND NOT EXISTS (SELECT 1 FROM public.refunds taken WHERE taken.payout_ref = p.id)
ORDER BY r.created_at, r.id
LIMIT {int(limit)};
"""
    )
    if not result.ok:
        logger.error("lookup of refunds that lost their payout failed")
        return []
    return [json.loads(row) for row in result.rows if row]


def relink_lost_payouts(service_client: Any, *, limit: int = FINISH_LIMIT) -> int:
    """Put back each lost link. One failure never stops the others.

    Counts only links this run put back itself, not one another worker got to first.
    """
    relinked = 0
    for found in refunds_with_a_lost_payout(limit):
        try:
            linked = mark_refund_awaiting_payout(
                service_client,
                refund_id=found["refund_id"],
                payout_ref=found["payout_id"],
                breakdown={
                    **(found["breakdown"] or {}),
                    "ledger_transaction_ids": found["ledger_transaction_ids"],
                    "lenco_reference": found["lenco_reference"],
                },
            )
        except Exception:
            logger.exception(
                "could not link a refund to its payout",
                extra={"refund_id": found["refund_id"], "payout_id": found["payout_id"]},
            )
            continue
        relinked += linked
    return relinked


def payouts_paid_with_refund_waiting(limit: int = FINISH_LIMIT) -> list[str]:
    """Paid customer-refund payouts whose refund still waits, oldest first."""
    result = run_sql_script(
        f"""
SELECT p.id::text
FROM public.refunds r
JOIN public.payouts p ON p.id = r.payout_ref
WHERE r.status = 'awaiting_payout'
  AND p.status = 'paid'
  AND p.resolve_snapshot->>'kind' = 'customer_refund'
ORDER BY r.created_at, r.id
LIMIT {int(limit)};
"""
    )
    if not result.ok:
        logger.error("lookup of paid refunds that still wait failed")
        return []
    return [row for row in result.rows if row]


def finish_paid_refunds(service_client: Any, *, limit: int = FINISH_LIMIT) -> int:
    """Complete each such refund the normal way. One failure never stops the others.

    Counts only refunds this run finished itself, not one another worker got to first.
    """
    finished = 0
    for payout_id in payouts_paid_with_refund_waiting(limit):
        try:
            outcome = _notify_customer_refund_paid(
                service_client, payout_id=payout_id, provider_status="successful"
            )
        except Exception:
            logger.exception(
                "could not finish a refund that is already paid",
                extra={"payout_id": payout_id},
            )
            continue
        finished += outcome is RefundFinish.FINISHED
    return finished
