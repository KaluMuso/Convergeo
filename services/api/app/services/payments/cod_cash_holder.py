"""Who holds the cash of a delivered cash (COD) order, and whether it may be booked.

* **Pickup** and **shop deliveries**: the shop took the cash itself. It is booked against
  what Convergeo owes the shop (``cod_collected_by_vendor``), never as platform cash.
* **Convergeo deliveries**: the rider took it. It becomes platform cash only once the
  rider's hand-in is recorded (``dispatch_requests.remittance_id``) for the full amount.

A delivery counts as the shop's own only on evidence: the order was sold with shop
delivery (``delivery_funding = 'vendor_self'``), or the shop's owner marked it sent and no
Convergeo dispatch carried it. Anything unclear counts as a Convergeo delivery, which
refuses the booking until the hand-in is on record instead of guessing who has the money.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.errors import AppError
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import sql_uuid

COLLECTED_BY_PLATFORM = "platform_courier"
COLLECTED_BY_VENDOR = "vendor"

#: Note prefix ``admin_orders.manual_dispatch`` writes when an admin names a courier.
_ADMIN_COURIER_NOTE_PREFIX = "[dispatch] courier="

REASON_NOT_REMITTED = "remittance_missing"
REASON_AMOUNT_DIFFERS = "remittance_amount_differs"
REASON_NO_DISPATCH = "no_delivery_record"


@dataclass(frozen=True, slots=True)
class CashCustody:
    """Who took the cash; for a rider, the amount handed in (``None`` = not recorded)."""

    collected_by: str
    remitted_ngwee: int | None = None
    has_delivery_record: bool = False

    def blocked_reason(self, collectable_ngwee: int) -> str | None:
        """Why this cash may not be booked yet, or ``None``."""
        if self.collected_by == COLLECTED_BY_VENDOR:
            return None
        if self.remitted_ngwee is None:
            return REASON_NOT_REMITTED if self.has_delivery_record else REASON_NO_DISPATCH
        if self.remitted_ngwee != collectable_ngwee:
            return REASON_AMOUNT_DIFFERS
        return None


def load_cash_custody(order_id: str) -> CashCustody:
    """Read the custody facts of one order. A failed lookup is a 503, never a guess."""
    order_sql = sql_uuid(order_id, "order_id")
    result = run_sql_script(
        f"""
SELECT json_build_object(
  'fulfilment', o.fulfilment,
  'delivery_funding', o.delivery_funding,
  'dispatch', (
    SELECT json_build_object(
      'remitted_ngwee',
      CASE WHEN d.remittance_id IS NOT NULL THEN d.cod_collected_ngwee END)
    FROM public.dispatch_requests d
    WHERE d.order_id = o.id AND d.direction = 'delivery'
      AND d.status IN ('requested', 'accepted', 'picked_up', 'delivered')
    ORDER BY (d.status = 'delivered') DESC, d.created_at DESC
    LIMIT 1),
  'shop_sent_it', coalesce((
    SELECT e.actor = v.owner_user_id
      AND NOT starts_with(coalesce(e.note, ''), {sql_literal(_ADMIN_COURIER_NOTE_PREFIX)})
    FROM public.order_events e
    JOIN public.vendors v ON v.id = o.vendor_id
    WHERE e.order_id = o.id AND e.to_status = 'shipped'
    ORDER BY e.created_at DESC, e.id DESC
    LIMIT 1), false)
)::text
FROM public.orders o
WHERE o.id = {order_sql};
"""
    )
    if not result.ok or not result.rows:
        raise AppError(
            code="cod_custody_lookup_failed",
            message="Could not check who holds the cash, so it was not booked",
            http_status=503,
            details={"reason": result.error or "order_not_found"},
        )
    row = json.loads(result.rows[-1])
    if row["fulfilment"] == "pickup":
        return CashCustody(COLLECTED_BY_VENDOR)
    dispatch = row["dispatch"]
    if dispatch is not None:
        return CashCustody(
            COLLECTED_BY_PLATFORM,
            remitted_ngwee=dispatch["remitted_ngwee"],
            has_delivery_record=True,
        )
    if row["delivery_funding"] == "vendor_self" or row["shop_sent_it"]:
        return CashCustody(COLLECTED_BY_VENDOR)
    return CashCustody(COLLECTED_BY_PLATFORM)


_BLOCKED_MESSAGES = {
    REASON_NOT_REMITTED: (
        "The rider's cash for this order is not recorded as received. "
        "Record the remittance first; that books the cash"
    ),
    REASON_AMOUNT_DIFFERS: (
        "The cash the rider handed in differs from this order's amount. "
        "Settle the difference before booking the cash"
    ),
    REASON_NO_DISPATCH: (
        "There is no record of who delivered this order or handed in its cash, "
        "so it cannot be booked"
    ),
}


def assert_cash_received(custody: CashCustody, *, collectable_ngwee: int) -> None:
    """Refuse to book rider cash that Convergeo has not received in full."""
    reason = custody.blocked_reason(collectable_ngwee)
    if reason is None:
        return
    raise AppError(
        code="cod_remittance_required",
        message=_BLOCKED_MESSAGES[reason],
        http_status=409,
        details={
            "reason": reason,
            "expected_ngwee": collectable_ngwee,
            "remitted_ngwee": custody.remitted_ngwee,
        },
    )
