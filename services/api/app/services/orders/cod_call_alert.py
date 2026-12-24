"""Tell the admins who can confirm a phone that a new cash delivery order needs a call.

A shop cannot send a cash-on-delivery order until the customer's phone is confirmed,
and only an admin can record that. One outbox email per such admin is written in the
same transaction as the order, so an order never exists without its alert queued.

The email carries the short order number and the amount only: never the customer's
phone number (the admin opens the order to see it).
"""

from __future__ import annotations

from app.services.orders.audit import sql_literal
from app.services.stock.claim import sql_uuid

COD_CALL_TEMPLATE = "admin_cod_confirm_call"
# The permissions accepted by POST /admin/orders/{order_id}/cod/confirm-phone.
CONFIRM_PERMISSIONS = ("logistics.manage", "finance.operate")


def cod_confirm_call_alert_sql(*, order_id: str, order_reference: str, total_ngwee: int) -> str:
    """One pending email row per admin allowed to confirm; a repeat inserts nothing."""
    order_sql = sql_uuid(order_id, "order_id")
    can_confirm = " OR ".join(
        f"public.has_admin_permission(ur.user_id, {sql_literal(p)})" for p in CONFIRM_PERMISSIONS
    )
    return f"""
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload, status)
SELECT
  '{COD_CALL_TEMPLATE}:' || {order_sql}::text || ':' || a.user_id::text || ':email',
  'email',
  '{COD_CALL_TEMPLATE}',
  jsonb_build_object(
    'recipient_id', a.user_id,
    'order_id', {order_sql}::text,
    'order_reference', {sql_literal(order_reference)},
    'amount_ngwee', {int(total_ngwee)}
  ),
  'pending'
FROM (
  SELECT DISTINCT ur.user_id FROM public.user_roles ur
  WHERE (ur.role IN ('admin', 'superadmin') OR ur.role LIKE 'rbac\\_%') AND ({can_confirm})
) AS a
ON CONFLICT (dedupe_key) DO NOTHING;
"""
