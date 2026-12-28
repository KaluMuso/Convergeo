"""Tell finance admins that a cancelled, paid order's refund did not start by itself.

When a shop cancels (or never accepts) a paid order the buyer is promised their money
back. If the refund cannot be created automatically (payouts switched off, no verified
paying number, provider outage) the money is owed and a person must pay it by hand.

This module ONLY tells people. It never creates, retries or changes a refund, ledger
row or payout. One outbox email per admin who can run finance (``finance.operate``),
once per order: the dedupe key holds the order id, so a repeat (the shop's retry, the
accept-deadline job running again) inserts nothing. The email carries the short order
code and the amount only: no phone number, no name.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.create import order_display_reference
from app.services.stock.claim import sql_uuid

logger = logging.getLogger(__name__)

REFUND_OWED_TEMPLATE: Final = "admin_refund_owed"
OWED_PERMISSIONS: Final = ("finance.operate",)


def refund_owed_alert_sql(*, order_id: str, order_reference: str, amount_ngwee: int) -> str:
    """One pending email row per finance admin; a repeat for the same order inserts nothing."""
    order_sql = sql_uuid(order_id, "order_id")
    can_pay = " OR ".join(
        f"public.has_admin_permission(ur.user_id, {sql_literal(p)})" for p in OWED_PERMISSIONS
    )
    return f"""
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload, status)
SELECT
  '{REFUND_OWED_TEMPLATE}:' || {order_sql}::text || ':' || a.user_id::text || ':email',
  'email',
  '{REFUND_OWED_TEMPLATE}',
  jsonb_build_object(
    'recipient_id', a.user_id,
    'order_id', {order_sql}::text,
    'order_reference', {sql_literal(order_reference)},
    'amount_ngwee', {int(amount_ngwee)}
  ),
  'pending'
FROM (
  SELECT DISTINCT ur.user_id FROM public.user_roles ur
  WHERE (ur.role IN ('admin', 'superadmin') OR ur.role LIKE 'rbac\\_%') AND ({can_pay})
) AS a
ON CONFLICT (dedupe_key) DO NOTHING;
"""


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return [data]
    return [row for row in (data or []) if isinstance(row, dict)]


def _order_amount_ngwee(service_client: Any, order_id: str) -> int | None:
    """Lines + delivery fee - coupon: what the buyer paid for this one order.

    ``orders`` has no total column (the same sum the order page and the "order accepted"
    message use). ``None`` when the lines cannot be read, so a wrong amount is never sent.
    """
    client = service_client.client
    items = _rows(
        client.table("order_items")
        .select("qty, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    if not items:
        return None
    total = sum(int(row["qty"]) * int(row["unit_price_ngwee"]) for row in items)
    orders = _rows(
        client.table("orders")
        .select("delivery_fee_ngwee, coupon_discount_ngwee")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    if orders:
        total += int(orders[0].get("delivery_fee_ngwee") or 0)
        total -= int(orders[0].get("coupon_discount_ngwee") or 0)
    return max(total, 0)


def alert_refund_owed(service_client: Any, *, order_id: str) -> bool:
    """Queue the finance emails. Never raises: the cancel has already happened."""
    try:
        amount = _order_amount_ngwee(service_client, order_id)
        if amount is None:
            logger.error(
                "refund owed alert not sent: order amount unreadable",
                extra={"alert": "refund_owed_alert_failed", "order_id": order_id},
            )
            return False
        result = run_sql_script(
            refund_owed_alert_sql(
                order_id=order_id,
                order_reference=order_display_reference(order_id),
                amount_ngwee=amount,
            )
        )
        if not result.ok:
            logger.error(
                "refund owed alert not sent: database refused",
                extra={"alert": "refund_owed_alert_failed", "order_id": order_id},
            )
            return False
    except Exception:
        logger.error(
            "refund owed alert not sent",
            extra={"alert": "refund_owed_alert_failed", "order_id": order_id},
            exc_info=True,
        )
        return False
    return True
