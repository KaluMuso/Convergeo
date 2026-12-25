"""The buyer's "we have your order" email for a cash order (#1613).

Queued in the same transaction as the order, so it exists exactly when the order does.
Email only: there is no approved WhatsApp template for it. The bell row for the buyer is
already written by the ``vendor_new_order`` outbox trigger, so this adds none.
"""

from __future__ import annotations

import json

from app.services.notifications.dedupe import build_dedupe_key
from app.services.orders.audit import sql_literal

BUYER_ORDER_PLACED_TEMPLATE = "order_placed"
_EVENT = "order.placed.buyer"


def cod_buyer_email_sql(
    *,
    order_id: str,
    order_reference: str,
    customer_id: str,
    total_ngwee: int,
    fulfilment: str,
) -> str:
    """One pending email row per order; a repeat inserts nothing."""
    payload = json.dumps(
        {
            "recipient_id": customer_id,
            "customer_id": customer_id,
            "order_id": order_id,
            "order_reference": order_reference,
            "total_ngwee": int(total_ngwee),
            "fulfilment": fulfilment,
        }
    )
    return f"""
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload, status)
VALUES (
  {sql_literal(build_dedupe_key(_EVENT, order_id, "email"))}, 'email',
  '{BUYER_ORDER_PLACED_TEMPLATE}', {sql_literal(payload)}::jsonb, 'pending'
) ON CONFLICT (dedupe_key) DO NOTHING;
"""
