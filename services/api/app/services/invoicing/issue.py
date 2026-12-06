"""Issue receipts / tax invoices for real orders (after-commit, best effort, idempotent).

``issue_receipt`` / ``issue_tax_invoice`` in ``builder`` take pre-assembled lines;
this module assembles them from the order rows and is what the payment-success and
order-completion hooks call. Invoicing must NEVER block or roll back money or order
state, so every public ``try_*`` function swallows and logs errors.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.services.invoicing.builder import (
    InvoiceInputLine,
    InvoicePayload,
    issue_receipt,
    issue_tax_invoice,
)
from app.services.orders.audit import run_sql_script

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def _uuid_literal(value: str) -> str:
    if not _UUID_RE.match(value):
        raise ValueError("must be a valid UUID")
    return f"'{value}'::uuid"


def load_order_invoice_lines(order_id: str) -> tuple[InvoiceInputLine, ...]:
    """Items + delivery fee + coupon discount for ``order_id`` (integer ngwee).

    The total equals what the buyer paid for this order (same arithmetic as
    ``payments.fulfillment._fetch_checkout_orders``): items + delivery - coupon.
    """
    order_sql = _uuid_literal(order_id)
    script = f"""
SELECT json_build_object(
  'items', coalesce((
    SELECT json_agg(json_build_object(
      'title', coalesce(oi.title_snapshot, oi.item_kind), 'qty', oi.qty,
      'unit', oi.unit_price_ngwee) ORDER BY oi.created_at, oi.id)
    FROM public.order_items oi WHERE oi.order_id = o.id), '[]'::json),
  'delivery', o.delivery_fee_ngwee,
  'coupon', coalesce((to_jsonb(o) ->> 'coupon_discount_ngwee')::bigint, 0)
)::text
FROM public.orders o WHERE o.id = {order_sql};
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise LookupError(f"order {order_id} not found for invoicing: {result.error}")
    data: dict[str, Any] = json.loads(result.rows[-1])
    lines = [
        InvoiceInputLine(str(i["title"]), int(i["qty"]), int(i["unit"])) for i in data["items"]
    ]
    if not lines:
        raise ValueError(f"order {order_id} has no items to invoice")
    if int(data["delivery"]) > 0:
        lines.append(InvoiceInputLine("Delivery", 1, int(data["delivery"])))
    if int(data["coupon"]) > 0:
        lines.append(InvoiceInputLine("Coupon discount", 1, int(data["coupon"]), is_discount=True))
    return tuple(lines)


def issue_receipt_for_order(order_id: str, *, payment_id: str) -> InvoicePayload:
    return issue_receipt(
        order_id=order_id, lines=load_order_invoice_lines(order_id), payment_id=payment_id
    )


def issue_tax_invoice_for_order(order_id: str) -> InvoicePayload:
    return issue_tax_invoice(order_id=order_id, lines=load_order_invoice_lines(order_id))


def _checkout_order_ids(checkout_group_id: str) -> list[str]:
    cg_sql = _uuid_literal(checkout_group_id)
    result = run_sql_script(
        "SELECT id::text FROM public.orders "
        f"WHERE checkout_group_id = {cg_sql} AND status <> 'cancelled' ORDER BY id;"
    )
    if not result.ok:
        raise LookupError(f"checkout order lookup failed: {result.error}")
    return [row for row in result.rows if _UUID_RE.match(row)]


def try_issue_receipts_for_checkout(*, payment_id: str, checkout_group_id: str) -> None:
    """After payment success commits: one receipt per order. Never raises."""
    try:
        order_ids = _checkout_order_ids(checkout_group_id)
    except Exception:
        logger.warning("receipt: order lookup failed for %s", checkout_group_id, exc_info=True)
        return
    for order_id in order_ids:
        try:
            issue_receipt_for_order(order_id, payment_id=payment_id)
        except Exception:
            logger.warning("receipt issue failed for order %s", order_id, exc_info=True)


def try_issue_tax_invoice(order_id: str) -> None:
    """After the guarded transition to ``completed`` commits. Never raises."""
    try:
        issue_tax_invoice_for_order(order_id)
    except Exception:
        logger.warning("tax invoice issue failed for order %s", order_id, exc_info=True)
