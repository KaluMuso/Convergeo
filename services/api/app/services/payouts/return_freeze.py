"""Payout freeze while a return is open on a shop's order (#1600).

King's rule (16 Dec): once a return is opened on an order, that order's shop earnings are
held and cannot be paid out until the return is resolved (completed or rejected).
Earnings = what the order's ``release_to_vendor`` posting credited to ``vendor_payable``.
"""

from __future__ import annotations

import re

from app.services.ledger.engine import LedgerError
from app.services.orders.audit import run_sql_script
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES

OPEN_RETURN_STATUSES = ("requested", "approved", "awaiting_hand_refund")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def frozen_by_open_returns_sql(vendor_sql: str) -> str:
    """SQL scalar: ngwee of the vendor's released earnings held by open returns.

    ``vendor_sql`` must already be a safe uuid literal / expression.
    """
    statuses = ", ".join(f"'{s}'" for s in OPEN_RETURN_STATUSES)
    refund_statuses = ", ".join(f"'{s}'" for s in sorted(ACTIVE_REFUND_STATUSES))
    return f"""(
  SELECT coalesce(sum(-lp.amount_ngwee), 0)
  FROM public.ledger_transactions lt
  JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
  JOIN public.ledger_accounts la ON la.id = lp.account_id
    AND la.kind = 'vendor_payable' AND la.vendor_id = {vendor_sql}
  WHERE lt.kind = 'release_to_vendor'
    AND lt.order_id IN (
      SELECT oi.order_id
      FROM public.returns r
      JOIN public.order_items oi ON oi.id = r.order_item_id
      JOIN public.orders o ON o.id = oi.order_id
      WHERE o.vendor_id = {vendor_sql}
        AND r.status IN ({statuses})
        -- A return whose refund already exists (in flight or done) has had its money
        -- handled by that refund, so it must not also hold the shop's earnings. This is
        -- what stops a change-of-mind return, filed as 'requested' and never completed,
        -- from freezing the order for ever.
        AND NOT EXISTS (
          SELECT 1 FROM public.refunds f
          WHERE f.source_key LIKE 'return-' || r.id::text || '%'
            AND f.status IN ({refund_statuses})
            -- A refund still pending/processing has taken nothing back from the shop until
            -- its ledger leg is posted; a stalled one must keep the earnings held.
            AND (f.status NOT IN ('pending', 'processing')
                 OR EXISTS (SELECT 1 FROM public.ledger_transactions t
                            WHERE t.refund_id = f.id)))
        AND NOT EXISTS (
          SELECT 1 FROM public.return_hand_refunds h WHERE h.return_id = r.id)
    )
)"""


def frozen_by_open_returns_ngwee(vendor_id: str) -> int:
    """Fail closed: an unreadable lookup raises instead of treating nothing as frozen."""
    if not _UUID_RE.match(vendor_id):
        msg = "vendor_id must be a valid UUID"
        raise ValueError(msg)
    sql = f"SELECT {frozen_by_open_returns_sql(f"'{vendor_id}'::uuid")}::text;"
    result = run_sql_script(sql)
    if not result.ok or not result.rows:
        raise LedgerError(f"open-return freeze lookup failed: {result.error}")
    try:
        return max(0, int(result.rows[0]))
    except (TypeError, ValueError) as exc:
        raise LedgerError("open-return freeze lookup returned a bad value") from exc
