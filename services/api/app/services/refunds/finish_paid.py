"""Finish refunds whose payout is already paid.

The payout row is marked ``paid`` first and the refund ``completed`` second. When the
second step fails, or the payout is confirmed before the refund says it is waiting, the
buyer has the money but the refund waits for ever: a paid payout is never looked at again.
Nothing here sends money, posts to the ledger or asks the provider.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.db import run_sql_script
from app.services.payouts.retry import _notify_customer_refund_paid
from app.services.refunds.state import RefundFinish

logger = logging.getLogger(__name__)

FINISH_LIMIT = 50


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
