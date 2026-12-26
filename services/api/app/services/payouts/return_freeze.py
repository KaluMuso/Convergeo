"""Payout freeze while a return or a dispute is open on a shop's order (#1600).

King's rule (16 Dec): once a return is opened on an order, that order's shop earnings are
held and cannot be paid out until the return is resolved (completed or rejected). A shop
can contest a return, which closes the return and opens a dispute in the same transaction
(``returns.park.contest_return``), so an open dispute holds the earnings the same way:
otherwise contesting would let the shop free its own money.
Earnings = what the order's ``release_to_vendor`` posting credited to ``vendor_payable``.
"""

from __future__ import annotations

import re

from app.services.escrow.release_accounting import OPEN_DISPUTE_STATUSES
from app.services.ledger.engine import LedgerError
from app.services.orders.audit import run_sql_script
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES

OPEN_RETURN_STATUSES = ("requested", "approved", "awaiting_hand_refund")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)


def frozen_by_open_returns_sql(vendor_sql: str) -> str:
    """SQL scalar: ngwee of the vendor's released earnings held by open returns/disputes.

    ``vendor_sql`` must already be a safe uuid literal / expression.
    """
    statuses = ", ".join(f"'{s}'" for s in OPEN_RETURN_STATUSES)
    dispute_statuses = ", ".join(f"'{s}'" for s in sorted(OPEN_DISPUTE_STATUSES))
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
      UNION
      SELECT d.order_id
      FROM public.disputes d
      JOIN public.orders o ON o.id = d.order_id
      WHERE o.vendor_id = {vendor_sql}
        AND d.status IN ({dispute_statuses})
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


def reserved_payouts_exceed_unfrozen_balance(vendor_id: str) -> bool:
    """True when a reserved, never-sent payout is no longer covered and must not be sent.

    A payout reserved before a return was opened still sits in ``payouts``. It may only be
    sent if every reserved payout is covered by the released balance that is NOT held. This
    also covers the return after it closes: recording the refund ends the hold but takes the
    money off the shop's balance, so sending the old payout would pay it out a second time.
    Reserving already required reserved <= released, so an untouched payout always passes.
    Fail closed: an unreadable lookup raises, so nothing is sent.
    """
    if not _UUID_RE.fullmatch(vendor_id):
        msg = "vendor_id must be a valid UUID"
        raise ValueError(msg)
    vendor_sql = f"'{vendor_id}'::uuid"
    sql = f"""
SELECT (b.released - r.reserved - f.frozen < 0)::text
FROM (SELECT {frozen_by_open_returns_sql(vendor_sql)} AS frozen) f,
     (SELECT greatest(0, -coalesce(sum(lp.amount_ngwee), 0)) AS released
        FROM public.ledger_accounts la
        JOIN public.ledger_postings lp ON lp.account_id = la.id
       WHERE la.kind = 'vendor_payable' AND la.vendor_id = {vendor_sql}) b,
     (SELECT coalesce(sum(p.amount_ngwee), 0) AS reserved
        FROM public.payouts p
       WHERE p.vendor_id = {vendor_sql}
         AND p.status IN ('pending', 'processing')
         AND coalesce(p.resolve_snapshot->>'deferred', 'false') <> 'true'
         AND coalesce(p.resolve_snapshot->>'kind', '') <> 'customer_refund') r;
"""
    result = run_sql_script(sql)
    if not result.ok or not result.rows:
        raise LedgerError(f"open-return freeze recheck failed: {result.error}")
    return result.rows[0].strip() != "false"
