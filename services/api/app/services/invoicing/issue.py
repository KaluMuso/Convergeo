"""Issue receipts / tax invoices for real orders (after-commit, best effort, idempotent).

``issue_receipt`` / ``issue_tax_invoice`` in ``builder`` take pre-assembled lines;
this module assembles them from the order rows and is what the payment-success and
order-completion hooks call. Invoicing must NEVER block or roll back money or order
state, so every public ``try_*`` function swallows and logs errors.
"""

from __future__ import annotations

import json
import logging
import os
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


# Platform identity printed on every document (King, 6 Dec). The TPIN is typed later by
# King in admin settings (platform_config key PLATFORM_TPIN_KEY); the INVOICE_PLATFORM_TPIN
# env value is the fallback. Never hardcoded.
PLATFORM_TPIN_KEY = "invoice_platform_tpin"
PLATFORM_LEGAL_NAME = "Convergeo Online Services"
PLATFORM_ADDRESS = "Plot 404A/100, Ibex Hill, Kabulonga, Lusaka"
PLATFORM_PACRA = "320180016220"
MARKETPLACE_LINE = (
    "Sold via Convergeo (Convergeo Online Services), marketplace and payment collector"
)


def load_seller_tax_ids(order_id: str) -> tuple[str | None, str | None]:
    """(seller TPIN, seller Smart Invoice no) for the order; ``(None, None)`` on ANY problem.

    Best effort by design: the columns come from migration 20261210000000, which may not be
    pushed yet (or a row may be null), and a receipt must never fail because of this lookup.
    """
    try:
        order_sql = _uuid_literal(order_id)
        result = run_sql_script(
            "SELECT json_build_object('tpin', b.tpin, "
            "'smart_invoice_no', o.seller_smart_invoice_no)::text "
            "FROM public.orders o JOIN public.vendors v ON v.id = o.vendor_id "
            "LEFT JOIN public.vendor_businesses b ON b.id = v.business_id "
            f"WHERE o.id = {order_sql};"
        )
        if not result.ok or not result.rows:
            return None, None
        row = json.loads(result.rows[-1])
        tpin = str(row.get("tpin") or "").strip() or None
        smart_no = str(row.get("smart_invoice_no") or "").strip() or None
        return tpin, smart_no
    except Exception:
        logger.info("seller tax ids unavailable for order %s", order_id, exc_info=True)
        return None, None


def load_platform_tpin() -> str | None:
    """Convergeo's own TPIN: admin setting first, then INVOICE_PLATFORM_TPIN; ``None`` if unset.

    Best effort like the seller lookup: a missing row or an unavailable database must never
    stop a receipt, so any problem falls through to the env value.
    """
    try:
        result = run_sql_script(
            "SELECT value #>> '{}' FROM public.platform_config "
            f"WHERE key = '{PLATFORM_TPIN_KEY}';"
        )
        if result.ok and result.rows:
            configured = str(result.rows[-1] or "").strip()
            if configured:
                return configured
    except Exception:
        logger.info("platform TPIN setting unavailable; using env fallback", exc_info=True)
    return (os.environ.get("INVOICE_PLATFORM_TPIN") or "").strip() or None


def load_invoice_meta(order_id: str) -> dict[str, Any]:
    """Facts frozen into the snapshot: shop, buyer, payment, platform. TPIN may be absent."""
    order_sql = _uuid_literal(order_id)
    script = f"""
SELECT json_build_object(
  'order_ref', o.id::text,
  'order_created_at', o.created_at,
  'fulfilment', o.fulfilment,
  'cod', o.cod,
  'shop_name', v.display_name,
  'buyer_name', p.display_name,
  'payment_rail', pay.rail,
  'payment_reference', pay.lenco_reference,
  'paid_at', pay.updated_at
)::text
FROM public.orders o
JOIN public.vendors v ON v.id = o.vendor_id
LEFT JOIN public.profiles p ON p.id = o.customer_id
LEFT JOIN LATERAL (
  SELECT rail, lenco_reference, updated_at FROM public.payments
  WHERE checkout_group_id = o.checkout_group_id AND status = 'success'
  ORDER BY updated_at DESC LIMIT 1
) pay ON true
WHERE o.id = {order_sql};
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise LookupError(f"order {order_id} not found for invoice meta: {result.error}")
    row: dict[str, Any] = json.loads(result.rows[-1])
    seller_tpin, smart_invoice_no = load_seller_tax_ids(order_id)
    rail = "cod" if row.get("cod") and not row.get("payment_rail") else row.get("payment_rail")
    return {
        "order_ref": row["order_ref"],
        "order_created_at": row.get("order_created_at"),
        "fulfilment": row.get("fulfilment"),
        "seller": {
            "name": row.get("shop_name") or "Convergeo shop",
            # vendor_businesses.tpin (migration 20261210000000); None => "not yet provided".
            "tpin": seller_tpin,
            # Optional ZRA Smart Invoice no. the seller issued for this order.
            "smart_invoice_no": smart_invoice_no,
            # No network call inside the payment/transition request (it would add latency to the
            # webhook). The shop logo is added when cached at upload time (follow-up PR).
            "logo_png_b64": None,
        },
        "platform": {
            "legal_name": PLATFORM_LEGAL_NAME,
            "brand": "Convergeo",
            "address": PLATFORM_ADDRESS,
            "pacra": PLATFORM_PACRA,
            "tpin": load_platform_tpin(),
            "marketplace_line": MARKETPLACE_LINE,
            "support_email": "support@vergeo5.com",
        },
        "buyer_name": row.get("buyer_name"),
        "payment": {
            "rail": rail,
            "reference": row.get("payment_reference"),
            "paid_at": row.get("paid_at"),
        },
    }


def issue_receipt_for_order(order_id: str, *, payment_id: str) -> InvoicePayload:
    return issue_receipt(
        order_id=order_id,
        lines=load_order_invoice_lines(order_id),
        payment_id=payment_id,
        meta=load_invoice_meta(order_id),
    )


def issue_tax_invoice_for_order(order_id: str) -> InvoicePayload:
    return issue_tax_invoice(
        order_id=order_id,
        lines=load_order_invoice_lines(order_id),
        meta=load_invoice_meta(order_id),
    )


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
