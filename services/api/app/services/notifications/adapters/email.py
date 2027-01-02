from __future__ import annotations

import html
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast
from zoneinfo import ZoneInfo

import httpx
from app.core.sentry import scrub
from app.core.site_url import public_site_url
from app.services.events.date_windows import format_lusaka_datetime
from app.services.notifications.adapters.base import (
    ChannelAdapter,
    FailureKind,
    OutboxMessage,
    SendResult,
    transport_failure_kind,
    transport_reason,
)
from app.services.notifications.alert_email import render_alert_email
from app.services.notifications.dedupe import dedupe_log_fields
from app.services.notifications.email_blocks import build_recommendations_html
from app.services.notifications.email_markup import build_order_jsonld
from app.services.notifications.order_cancelled_copy import (
    ORDER_CANCELLED_PAYMENT_NEXT_STEP as _ORDER_CANCELLED_PAYMENT_NEXT_STEP,
)
from app.services.notifications.templates.email_catalog import (
    CATALOG,
    RICH_ORDER_COPY,
    RICH_ORDER_LABELS,
    RichOrderItem,
)
from app.services.payments.money import ngwee_to_major_str

logger = logging.getLogger(__name__)

RESEND_API_KEY_ENV = "RESEND_API_KEY"
RESEND_SENDER_DOMAIN_ENV = "RESEND_SENDER_DOMAIN"
RESEND_REPLY_TO_ENV = "RESEND_REPLY_TO"
RESEND_API_URL = "https://api.resend.com/emails"
# vergeo5.com is already verified in Resend. Switch to mail.vergeo5.com by setting
# RESEND_SENDER_DOMAIN=mail.vergeo5.com once that subdomain shows Verified in Resend;
# an unverified sender domain makes every send fail with 403.
DEFAULT_SENDER_DOMAIN = "vergeo5.com"
DEFAULT_REPLY_TO = "support@vergeo5.com"


@dataclass(frozen=True)
class EmailStream:
    """One filterable mail stream: fixed sender name, mailbox and subject prefix.

    King, 28 Nov 2026: every email we send carries a consistent sender and subject
    prefix so it can be filtered. Only the sender and prefix are standardised; the
    friendly subject wording after the prefix stays per template. Ops alerts
    ("Convergeo Alerts" <alerts@...>, "[Convergeo Alert P0]") are sent by n8n, not here.
    """

    display_name: str
    local_part: str
    subject_prefix: str

    def sender(self, domain: str) -> str:
        return f"{self.display_name} <{self.local_part}@{domain}>"


ORDERS_STREAM = EmailStream("Convergeo Orders", "orders", "[Convergeo Order]")
PAYMENTS_STREAM = EmailStream("Convergeo Payments", "payments", "[Convergeo Payment]")
VENDORS_STREAM = EmailStream("Convergeo Vendors", "vendors", "[Convergeo Vendor]")

EMAIL_TEMPLATES: dict[str, dict[str, dict[str, str]]] = {
    "payment_receipt": {
        "en": {
            "subject_key": "notifications.email.receipt.subject",
            "subject": "Your Convergeo receipt — order {order_id}",
            "body_key": "notifications.email.receipt.body",
            "body": (
                "<p>Thank you for your payment.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p><strong>Amount:</strong> K{amount}</p>"
                "<p>Funds are held safely by Convergeo until delivery.</p>"
            ),
        },
    },
    "order_receipt": {
        "en": {
            "subject_key": "notifications.email.receipt.subject",
            "subject": "Your Convergeo receipt — order {order_id}",
            "body_key": "notifications.email.receipt.body",
            "body": (
                "<p>Thank you for your order.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p><strong>Total:</strong> K{amount}</p>"
            ),
        },
    },
    "kyc_approved": {
        "en": {
            "subject_key": "notifications.email.kyc.approved.subject",
            "subject": "Your Convergeo ID check is approved",
            "body_key": "notifications.email.kyc.approved.body",
            "body": (
                "<p>Good news. Your ID check is approved.</p>"
                "<p>You can now put your products on Convergeo.</p>"
            ),
        },
    },
    "kyc_rejected": {
        "en": {
            "subject_key": "notifications.email.kyc.rejected.subject",
            "subject": "Your Convergeo ID check needs a fix",
            "body_key": "notifications.email.kyc.rejected.body",
            "body": (
                "<p>We could not approve your ID check yet.</p>"
                "<p>Open the Convergeo vendor app and choose Fix your ID verification "
                "to see why, then send your documents again.</p>"
            ),
        },
    },
    "business_verified": {
        "en": {
            "subject_key": "notifications.email.business.verified.subject",
            "subject": "Your Convergeo business account is verified",
            "body_key": "notifications.email.business.verified.body",
            "body": (
                "<p>Good news — your business account is verified.</p>"
                "<p>Business mode is now on: you can browse and buy wholesale "
                "supplies with tier pricing across Convergeo.</p>"
            ),
        },
    },
    "business_rejected": {
        "en": {
            "subject_key": "notifications.email.business.rejected.subject",
            "subject": "Your Convergeo business verification needs attention",
            "body_key": "notifications.email.business.rejected.body",
            "body": (
                "<p>We could not verify your business account.</p>"
                "<p><strong>Reason:</strong> {reason}</p>"
                "<p>Please update your details and resubmit from your account.</p>"
            ),
        },
    },
    # --- Lifecycle events (also the WhatsApp/SMS template ids, so a WhatsApp send
    # can fail over to an email row carrying the same template + payload). ---------
    "order_confirmed": {
        "en": {
            "subject_key": "notifications.email.order_confirmed.subject",
            "subject": "Your Convergeo order {order_id} is confirmed",
            "body_key": "notifications.email.order_confirmed.body",
            "body": (
                "<p>Your order is confirmed.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p><strong>Total:</strong> K{amount}</p>"
                "{payment_line}"
            ),
        },
    },
    "payment_received": {
        "en": {
            "subject_key": "notifications.email.payment_received.subject",
            "subject": "Convergeo received your payment of K{amount}",
            "body_key": "notifications.email.payment_received.body",
            "body": (
                "<p>We received your payment.</p>"
                "<p><strong>Amount:</strong> K{amount}</p>"
                # The event carries the payment reference, not an order number: one payment
                # can cover orders from several shops.
                "<p><strong>Payment reference:</strong> {order_id}</p>"
                "<p>Funds are held safely by Convergeo until delivery.</p>"
            ),
        },
    },
    "order_shipped": {
        "en": {
            "subject_key": "notifications.email.order_shipped.subject",
            "subject": "Your Convergeo order {order_id} is on its way",
            "body_key": "notifications.email.order_shipped.body",
            "body": (
                "<p>Your order is on its way.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p>{tracking_info}</p>"
            ),
        },
    },
    "order_ready_pickup": {
        "en": {
            "subject_key": "notifications.email.order_ready_pickup.subject",
            "subject": "Your Convergeo order {order_id} is ready for pickup",
            "body_key": "notifications.email.order_ready_pickup.body",
            "body": (
                "<p>Your order is ready for pickup.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p>For your safety we never put the pickup PIN in an email. Sign in to "
                "Convergeo, open My orders and tap this order to see your PIN and QR code. "
                "Show it to the seller when you collect.</p>"
            ),
        },
    },
    "order_delivered": {
        "en": {
            "subject_key": "notifications.email.order_delivered.subject",
            "subject": "Your Convergeo order {order_id} was delivered",
            "body_key": "notifications.email.order_delivered.body",
            "body": (
                "<p>Your order {order_id} was delivered.</p>"
                "<p>Thank you for shopping with Convergeo.</p>"
            ),
        },
    },
    "order_packed": {
        "en": {
            "subject_key": "notifications.email.order_packed.subject",
            "subject": "Your Convergeo order {order_id} is being packed",
            "body_key": "notifications.email.order_packed.body",
            "body": (
                "<p>Your order is being packed.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p>Open Convergeo and go to My orders for details.</p>"
            ),
        },
    },
    "vendor_new_order": {
        "en": {
            "subject_key": "notifications.email.vendor_new_order.subject",
            "subject": "New Convergeo order {order_id}",
            "body_key": "notifications.email.vendor_new_order.body",
            "body": (
                "<p>You have a new order.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p><strong>Item:</strong> {quantity} x {product_title}</p>"
                "<p>Open the vendor app to accept and prepare it.</p>"
            ),
        },
    },
    "rfq_job_broadcast": {
        "en": {
            "subject_key": "notifications.email.rfq_job_broadcast.subject",
            "subject": "New {category} request on Convergeo",
            "body_key": "notifications.email.rfq_job_broadcast.body",
            "body": (
                "<p>A customer is looking for {category} near {service_area}.</p>"
                "<p>{description_preview}</p>"
                "<p>Open the Convergeo vendor app and go to Jobs to send your quote.</p>"
            ),
        },
    },
    # Courier dispatch v1: the body is the same pre-rendered message the admin
    # board offers as "Copy message" (app.services.dispatch.message).
    "courier_dispatch_request": {
        "en": {
            "subject_key": "notifications.email.courier_dispatch_request.subject",
            "subject": "Convergeo delivery request {order_id}",
            "body_key": "notifications.email.courier_dispatch_request.body",
            "body": ("<p>New delivery job from Convergeo.</p><p>{dispatch_message}</p>"),
        },
    },
    "dispatch_stale_alert": {
        "en": {
            "subject_key": "notifications.email.dispatch_stale_alert.subject",
            "subject": "Dispatch {order_id} not accepted",
            "body_key": "notifications.email.dispatch_stale_alert.body",
            "body": (
                "<p>Dispatch for order {order_id} is still waiting for courier acceptance.</p>"
            ),
        },
    },
    "service_quote_accepted": {
        "en": {
            "subject_key": "notifications.email.service_quote_accepted.subject",
            "subject": "Your Convergeo quote was accepted",
            "body_key": "notifications.email.service_quote_accepted.body",
            "body": (
                "<p>Good news — a customer accepted your quote.</p>"
                "<p><strong>Deposit:</strong> K{deposit}</p>"
                "<p><strong>Job total:</strong> K{total}</p>"
                # Sent at acceptance, before the customer has paid the deposit.
                "<p>The customer still has to pay the deposit. "
                "Wait for the payment before you start the job.</p>"
            ),
        },
    },
    "rfq_quoted": {
        "en": {
            "subject_key": "notifications.email.rfq_quoted.subject",
            "subject": "You received a quote on Convergeo",
            "body_key": "notifications.email.rfq_quoted.body",
            "body": (
                "<p>A provider sent you a quote of <strong>K{quote_price}</strong>.</p>"
                "<p>Open the Convergeo app to review and accept it.</p>"
            ),
        },
    },
    "import_quote_ready": {
        "en": {
            "subject_key": "notifications.email.import_quote_ready.subject",
            "subject": "Your import quote is ready",
            "body_key": "notifications.email.import_quote_ready.body",
            "body": (
                "<p>We prepared a landed-cost estimate for <strong>{import_title}</strong>: "
                "about <strong>K{import_total}</strong> in total.</p>"
                "<p>This is an estimate, not an offer. Open Source in the Convergeo "
                "vendor app to see the full breakdown.</p>"
            ),
        },
    },
    "order_cancelled": {
        "en": {
            "subject_key": "notifications.email.order_cancelled.subject",
            "subject": "Your Convergeo order {order_id} was cancelled",
            "body_key": "notifications.email.order_cancelled.body",
            "body": (
                "<p>Your order was cancelled.</p>"
                "<p><strong>Order:</strong> {order_id}</p>"
                "<p>{refund_detail}</p>"
            ),
        },
    },
    "payment_failed": {
        "en": {
            "subject_key": "notifications.email.payment_failed.subject",
            "subject": "Your Convergeo payment did not go through",
            "body_key": "notifications.email.payment_failed.body",
            "body": (
                "<p>Your payment of K{amount} did not go through.</p>"
                "<p>If you were charged, please contact support and we will sort it out.</p>"
                "{retry_line}"
            ),
        },
    },
    "order_completed": {
        "en": {
            "subject_key": "notifications.email.order_completed.subject",
            "subject": "Your Convergeo order {order_id} is complete",
            "body_key": "notifications.email.order_completed.body",
            "body": (
                "<p>Your order {order_id} is complete.</p>"
                "<p>Thank you for shopping with Convergeo.</p>"
            ),
        },
    },
    "ticket_issued": {
        "en": {
            "subject_key": "notifications.email.ticket_issued.subject",
            "subject": "Your ticket for {event_title} is ready",
            "body_key": "notifications.email.ticket_issued.body",
            "body": (
                "<p>Your ticket for <strong>{event_title}</strong> is ready.</p>"
                "<p>Open My tickets in the Convergeo app and show the QR code at the door.</p>"
            ),
        },
    },
    "dispute_opened": {
        "en": {
            "subject_key": "notifications.email.dispute_opened.subject",
            "subject": "A dispute was opened on order {order_id}",
            "body_key": "notifications.email.dispute_opened.body",
            "body": (
                "<p>A customer opened a dispute on order {order_id}.</p>"
                "<p>Open the vendor app to read the details and respond.</p>"
            ),
        },
    },
    "dispute_resolved": {
        "en": {
            "subject_key": "notifications.email.dispute_resolved.subject",
            "subject": "The dispute on order {order_id} is resolved",
            "body_key": "notifications.email.dispute_resolved.body",
            "body": (
                "<p>The dispute on order {order_id} is resolved.</p><p>{resolution_summary}</p>"
            ),
        },
    },
    "vendor_weekly_digest": {
        "en": {
            "subject_key": "notifications.email.vendor_weekly_digest.subject",
            "subject": "Your Convergeo week: {digest_orders} orders, K{digest_sales} in sales",
            "body_key": "notifications.email.vendor_weekly_digest.body",
            "body": (
                "<p>Your week on Convergeo, {shop_name}:</p>"
                "<p><strong>Orders:</strong> {digest_orders}<br>"
                "<strong>Sales:</strong> K{digest_sales}<br>"
                "<strong>Top item:</strong> {digest_top_item}<br>"
                "<strong>New followers:</strong> {digest_followers}<br>"
                "<strong>Actions waiting for you:</strong> {digest_pending}<br>"
                "<strong>Next payout to you:</strong> {digest_payout}</p>"
                "<p>Open the vendor app for the full picture.</p>"
            ),
        },
    },
    "payout_sent": {
        "en": {
            "subject_key": "notifications.email.payout_sent.subject",
            "subject": "We sent K{sent_amount} to your Mobile Money",
            "body_key": "notifications.email.payout_sent.body",
            "body": (
                "<p>We sent your payout to your {destination_label}.</p>"
                "{payout_fee_line}"
                "<p>Thank you for selling on Convergeo.</p>"
            ),
        },
    },
    "payout_failed": {
        "en": {
            "subject_key": "notifications.email.payout_failed.subject",
            "subject": "Your Convergeo payout of K{amount} could not be sent",
            "body_key": "notifications.email.payout_failed.body",
            "body": (
                "<p>Your payout of K{amount} could not be sent.</p>"
                "<p>{failure_hint}</p>"
                "<p>We will retry once your details are correct.</p>"
            ),
        },
    },
}


_STREAM_BY_NAME: dict[str, EmailStream] = {
    "orders": ORDERS_STREAM,
    "payments": PAYMENTS_STREAM,
    "vendors": VENDORS_STREAM,
}
for _name, (_stream, _subject, _body) in CATALOG.items():
    EMAIL_TEMPLATES[_name] = {
        "en": {
            "subject_key": f"notifications.email.{_name}.subject",
            "subject": _subject,
            "body_key": f"notifications.email.{_name}.body",
            "body": _body,
        },
    }


# Which stream each template belongs to. Every template must be listed (a test
# enforces it), so a new template cannot silently go out under the wrong sender.
TEMPLATE_STREAMS: dict[str, EmailStream] = {
    # Payments, payouts, refunds.
    "payment_receipt": PAYMENTS_STREAM,
    "payment_received": PAYMENTS_STREAM,
    "payment_failed": PAYMENTS_STREAM,
    "payout_sent": PAYMENTS_STREAM,
    "payout_failed": PAYMENTS_STREAM,
    # KYC and vendor/business account.
    "kyc_approved": VENDORS_STREAM,
    "kyc_rejected": VENDORS_STREAM,
    "business_verified": VENDORS_STREAM,
    "business_rejected": VENDORS_STREAM,
    # Orders, tickets, services/RFQ, delivery, disputes.
    "order_receipt": ORDERS_STREAM,
    "order_confirmed": ORDERS_STREAM,
    "order_packed": ORDERS_STREAM,
    "order_shipped": ORDERS_STREAM,
    "order_ready_pickup": ORDERS_STREAM,
    "order_delivered": ORDERS_STREAM,
    "order_cancelled": ORDERS_STREAM,
    "order_completed": ORDERS_STREAM,
    "vendor_new_order": ORDERS_STREAM,
    "rfq_job_broadcast": ORDERS_STREAM,
    "rfq_quoted": ORDERS_STREAM,
    "service_quote_accepted": ORDERS_STREAM,
    "import_quote_ready": ORDERS_STREAM,
    "courier_dispatch_request": ORDERS_STREAM,
    "dispatch_stale_alert": ORDERS_STREAM,
    "ticket_issued": ORDERS_STREAM,
    "dispute_opened": ORDERS_STREAM,
    "dispute_resolved": ORDERS_STREAM,
    # Weekly seller digest (WhatsApp-first; email when WhatsApp is not configured).
    "vendor_weekly_digest": VENDORS_STREAM,
    **{name: _STREAM_BY_NAME[entry[0]] for name, entry in CATALOG.items()},
}


def email_stream_for(template: str | None) -> EmailStream:
    """Stream for a template (an unknown template never gets sent; see ``send``)."""
    return TEMPLATE_STREAMS.get(template or "", ORDERS_STREAM)


class UnknownEmailTemplateError(ValueError):
    """Raised instead of silently rendering some other template (never a fake receipt)."""


_ORDER_STATUS_LABELS = {
    "confirmed": "confirmed by the seller",
    "cancelled": "declined by the seller",
    "processing": "being packed",
    "shipped": "on its way",
    "ready": "ready for pickup",
    "delivered": "delivered",
}


def order_status_label(payload: Mapping[str, Any]) -> str:
    """Buyer-facing status phrase. Delivery `ready` is waiting for a rider, not in transit."""
    status = str(payload.get("to_status") or "")
    if status == "ready" and str(payload.get("fulfilment") or "") == "delivery":
        return "waiting for a rider to collect it"
    return _ORDER_STATUS_LABELS.get(status, "updated")


def _format_amount(payload: dict[str, Any]) -> str:
    for key in ("amount_ngwee", "total_ngwee"):
        value = payload.get(key)
        if isinstance(value, int):
            return ngwee_to_major_str(value)
    amount = payload.get("amount")
    if amount is not None:
        return str(amount)
    return "0.00"


def _payout_fee_line(payload: dict[str, Any]) -> str:
    """ "The transfer fee (K8.50) was taken off this payout." when a fee was deducted."""
    fee = payload.get("fee_ngwee")
    net = payload.get("net_ngwee")
    if not (isinstance(fee, int) and isinstance(net, int) and fee > 0):
        return ""
    return html.escape(
        f"The transfer fee (K{ngwee_to_major_str(fee)}) was taken off this payout: "
        f"K{_format_amount(payload)} - K{ngwee_to_major_str(fee)} = "
        f"K{ngwee_to_major_str(net)} sent."
    ).join(("<p>", "</p>"))


def _payout_sent_amount(payload: dict[str, Any]) -> str:
    """Amount that actually reaches the vendor: net of the transfer fee when one was taken."""
    fee = payload.get("fee_ngwee")
    net = payload.get("net_ngwee")
    if isinstance(fee, int) and isinstance(net, int) and fee > 0:
        return ngwee_to_major_str(net)
    return _format_amount(payload)


def _ngwee_field(payload: dict[str, Any], key: str) -> str:
    """Integer-ngwee payload field → major-unit string, or '0.00' when absent."""
    value = payload.get(key)
    return ngwee_to_major_str(value) if isinstance(value, int) else "0.00"


ORDER_EMAILS_V2_ENV = "ORDER_EMAILS_V2"


def order_emails_v2_enabled() -> bool:
    """New order-email content (rich order emails, B2 to B5 of #1387); default OFF."""
    return os.environ.get(ORDER_EMAILS_V2_ENV, "").strip().lower() == "true"


RICH_ORDER_EMAIL_TEMPLATES: frozenset[str] = frozenset(
    {
        "payment_received",
        "order_confirmed",
        "order_packed",
        "order_ready_pickup",
        "order_shipped",
        "order_delivered",
        "order_receipt",
    }
)

_MAX_RICH_ITEMS = 5
_ITEM_IMAGE_PX = 64


def _rich_copy(template: str, order_id: str) -> dict[str, str]:
    raw = RICH_ORDER_COPY.get(template, {"status": "Order update", "lead": "Order {order_id}."})
    return {key: value.format(order_id=order_id) for key, value in raw.items()}


def _item_price_ngwee(item: RichOrderItem) -> int | None:
    for key in ("unit_price_ngwee", "price_ngwee"):
        value = item.get(key)
        if isinstance(value, int):
            return value
    return None


def _payload_supports_rich_order(template: str, payload: dict[str, Any]) -> bool:
    if not order_emails_v2_enabled() or template not in RICH_ORDER_EMAIL_TEMPLATES:
        return False
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        return False
    first = items[0]
    return isinstance(first, dict) and bool(str(first.get("title") or "").strip())


def _bullet_button(label: str, href: str, *, secondary: bool = False) -> str:
    if not href:
        return ""
    safe_label = html.escape(label)
    safe_href = html.escape(href, quote=True)
    bg = "#f3f4f6" if secondary else "#111827"
    fg = "#111827" if secondary else "#ffffff"
    border = "border:1px solid #d1d5db;" if secondary else ""
    return (
        '<table role="presentation" cellspacing="0" cellpadding="0" '
        'style="margin:0 0 8px 0;width:100%;max-width:280px">'
        "<tr><td>"
        f'<a href="{safe_href}" style="display:block;box-sizing:border-box;width:100%;'
        f"padding:12px 16px;background:{bg};color:{fg};text-decoration:none;font-family:Arial,"
        f"Helvetica,sans-serif;font-size:14px;font-weight:600;text-align:center;"
        f'border-radius:6px;{border}">{safe_label}</a>'
        "</td></tr></table>"
    )


def _item_row_html(item: RichOrderItem, labels: dict[str, str]) -> str:
    title = html.escape(str(item.get("title") or "Item"))
    qty = item.get("qty")
    qty_label = labels["qty"].format(qty=html.escape(str(qty if qty is not None else 1)))
    price_ngwee = _item_price_ngwee(item)
    if price_ngwee is not None:
        price_str = html.escape(f"K{ngwee_to_major_str(price_ngwee)}")
    else:
        price_str = html.escape("K0.00")
    discount = item.get("discount_percent")
    compare_ngwee = item.get("compare_at_ngwee")
    price_cell = price_str
    if isinstance(discount, int) and discount >= 5 and isinstance(compare_ngwee, int):
        compare_str = html.escape(f"K{ngwee_to_major_str(compare_ngwee)}")
        pct = html.escape(str(discount))
        price_cell = (
            f'<span style="color:#9ca3af;text-decoration:line-through;font-size:12px">'
            f"{compare_str}</span> "
            f"{price_str} "
            f'<span style="color:#dc2626;font-size:12px;font-weight:600">-{pct}%</span>'
        )
    image_url = str(item.get("image_url") or "").strip()
    if image_url:
        safe_img = html.escape(image_url, quote=True)
        thumb = (
            f'<img src="{safe_img}" alt="" width="{_ITEM_IMAGE_PX}" height="{_ITEM_IMAGE_PX}" '
            f'style="display:block;width:{_ITEM_IMAGE_PX}px;height:{_ITEM_IMAGE_PX}px;'
            'object-fit:cover;border-radius:6px;border:0" />'
        )
    else:
        thumb = (
            f'<p style="margin:0;width:{_ITEM_IMAGE_PX}px;height:{_ITEM_IMAGE_PX}px;'
            "line-height:"
            f"{_ITEM_IMAGE_PX}px;text-align:center;background:#e5e7eb;color:#6b7280;"
            f'font-size:11px;border-radius:6px;font-family:Arial,Helvetica,sans-serif">'
            "—</p>"
        )
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="margin:0 0 12px 0;border-bottom:1px solid #eeeeee">'
        "<tr>"
        f'<td width="{_ITEM_IMAGE_PX}" valign="top" style="padding:0 12px 12px 0">{thumb}</td>'
        '<td valign="top" style="padding:0 0 12px 0;font-family:Arial,Helvetica,sans-serif">'
        '<p style="margin:0 0 6px 0;font-size:14px;line-height:1.35;'
        'color:#111827;font-weight:600">'
        f"{title}</p>"
        f'<p style="margin:0 0 4px 0;font-size:12px;color:#6b7280">{qty_label}</p>'
        f'<p style="margin:0;font-size:14px;color:#111827">{price_cell}</p>'
        "</td></tr></table>"
    )


def _tracking_info(template: str, payload: dict[str, Any]) -> str:
    if template != "order_shipped":
        return ""
    return str(payload.get("tracking_info") or "").strip()


def _delivery_address(payload: dict[str, Any]) -> str:
    """Empty for pickup: there is no delivery address to show."""
    if payload.get("fulfilment") == "pickup":
        return ""
    return str(payload.get("address_label") or "").strip()


def _unlisted_count(payload: dict[str, Any], listed: int) -> int:
    """Order lines beyond the ones shown; the payload only carries the first few."""
    total = payload.get("item_count")
    if not isinstance(total, int):
        items = payload.get("items")
        total = len(items) if isinstance(items, list) else listed
    return max(total - listed, 0)


def _has_amount(payload: dict[str, Any]) -> bool:
    return any(isinstance(payload.get(k), int) for k in ("amount_ngwee", "total_ngwee")) or (
        payload.get("amount") is not None
    )


def build_rich_order_email_html(
    template: str,
    *,
    order_id: str,
    amount_major: str,
    payload: dict[str, Any],
) -> str:
    labels = RICH_ORDER_LABELS
    copy = _rich_copy(template, order_id)
    items_raw = payload.get("items")
    items: list[RichOrderItem] = []
    if isinstance(items_raw, list):
        items = [cast(RichOrderItem, row) for row in items_raw if isinstance(row, dict)]
    shown = items[:_MAX_RICH_ITEMS]
    extra = _unlisted_count(payload, len(shown))
    track_url = str(payload.get("track_url") or "").strip()
    order_url = str(payload.get("order_url") or "").strip()
    first_item_url = str(shown[0].get("item_url") or "").strip() if shown else ""
    address = _delivery_address(payload)
    rows = "".join(_item_row_html(item, labels) for item in shown)
    tracking = _tracking_info(template, payload)
    tracking_line = ""
    if tracking:
        tracking_line = (
            f'<p style="margin:0 0 16px 0;font-size:14px;color:#374151">{html.escape(tracking)}</p>'
        )
    more_line = ""
    if extra > 0:
        more_line = (
            f'<p style="margin:0 0 16px 0;font-size:13px;color:#6b7280;'
            f'font-family:Arial,Helvetica,sans-serif">'
            f"{html.escape(labels['and_more'].format(count=extra))}</p>"
        )
    address_block = ""
    if address:
        address_block = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin:16px 0;background:#f9fafb;border-radius:8px">'
            '<tr><td style="padding:12px 14px;font-family:Arial,Helvetica,sans-serif">'
            f'<p style="margin:0 0 4px 0;font-size:12px;color:#6b7280;font-weight:600">'
            f"{html.escape(labels['delivery'])}</p>"
            f'<p style="margin:0;font-size:14px;color:#111827;line-height:1.4">'
            f"{html.escape(address)}</p>"
            "</td></tr></table>"
        )
    buttons = (
        _bullet_button(labels["track"], track_url)
        + _bullet_button(labels["view_order"], "" if order_url == track_url else order_url)
        + _bullet_button(labels["view_item"], first_item_url, secondary=True)
    )
    total_line = (
        ""
        if not _has_amount(payload)
        else (
            f'<p style="margin:16px 0 4px 0;font-size:12px;color:#6b7280;'
            f'font-family:Arial,Helvetica,sans-serif">{html.escape(labels["order_total"])}</p>'
            f'<p style="margin:0 0 16px 0;font-size:18px;font-weight:700;color:#111827;'
            f'font-family:Arial,Helvetica,sans-serif">K{html.escape(amount_major)}</p>'
        )
    )
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:600px;margin:0 auto;background:#ffffff">'
        '<tr><td style="padding:20px 16px 8px 16px;font-family:Arial,Helvetica,sans-serif">'
        '<p style="margin:0 0 4px 0;font-size:22px;font-weight:700;color:#111827">Convergeo</p>'
        '<p style="margin:0 0 16px 0;font-size:12px;color:#6b7280">shop at vergeo5.com</p>'
        f'<p style="margin:0 0 8px 0;font-size:18px;font-weight:700;color:#111827">'
        f"{html.escape(copy['status'])}</p>"
        f'<p style="margin:0 0 16px 0;font-size:14px;line-height:1.45;color:#374151">'
        f"{html.escape(copy['lead'])}</p>"
        f'<p style="margin:0 0 12px 0;font-size:12px;color:#6b7280">'
        f'Order <strong style="color:#111827">{html.escape(order_id)}</strong></p>'
        f"{tracking_line}{rows}{more_line}{address_block}{total_line}{buttons}"
        "</td></tr></table>"
    )


def build_rich_order_email_plain(
    template: str,
    *,
    order_id: str,
    amount_major: str,
    payload: dict[str, Any],
) -> str:
    labels = RICH_ORDER_LABELS
    copy = _rich_copy(template, order_id)
    lines = [
        "Convergeo",
        "shop at vergeo5.com",
        "",
        copy["status"],
        copy["lead"],
        f"Order {order_id}",
        "",
    ]
    tracking = _tracking_info(template, payload)
    if tracking:
        lines.extend([tracking, ""])
    items_raw = payload.get("items")
    if isinstance(items_raw, list):
        shown = 0
        for row in items_raw:
            if not isinstance(row, dict) or shown >= _MAX_RICH_ITEMS:
                continue
            title = str(row.get("title") or "Item")
            qty = row.get("qty")
            price_ngwee = _item_price_ngwee(cast(RichOrderItem, row))
            price = f"K{ngwee_to_major_str(price_ngwee)}" if price_ngwee is not None else "K0.00"
            lines.append(f"- {title} (Qty {qty if qty is not None else 1}) {price}")
            shown += 1
        extra = _unlisted_count(payload, shown)
        if extra > 0:
            lines.append(labels["and_more"].format(count=extra))
    address = _delivery_address(payload)
    if address:
        lines.extend(["", f"{labels['delivery']}: {address}"])
    if _has_amount(payload):
        lines.extend(["", f"{labels['order_total']}: K{amount_major}"])
    lines.append("")
    track_url = str(payload.get("track_url") or "").strip()
    order_url = str(payload.get("order_url") or "").strip()
    first_item_url = ""
    if isinstance(items_raw, list) and items_raw and isinstance(items_raw[0], dict):
        first_item_url = str(items_raw[0].get("item_url") or "").strip()
    if track_url:
        lines.append(f"{labels['track']}: {track_url}")
    if order_url and order_url != track_url:
        lines.append(f"{labels['view_order']}: {order_url}")
    if first_item_url:
        lines.append(f"{labels['view_item']}: {first_item_url}")
    return "\n".join(lines)


def _plain_text_from_html_body(html_body: str) -> str:
    # Order markup is data for mail clients, never readable text.
    text = re.sub(r"<script\b.*?</script>", "", html_body, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(p|h3|ul)>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</li>", "\n", text, flags=re.IGNORECASE)
    # Keep where each link goes.
    text = re.sub(r'<a href="([^"]*)"[^>]*>(.*?)</a>', r"\2 (\1)", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(text)).strip()


def _effective_template(template: str, payload: dict[str, Any]) -> str:
    if (
        template == "order_status_changed"
        and payload.get("to_status") == "processing"
        and order_emails_v2_enabled()
    ):
        return "order_packed"  # dedicated "packed" copy; the outbox row is unchanged
    return template


def _confirmed_payment_line(payload: dict[str, Any]) -> str:
    """Payment sentence for order_confirmed: money-held claim only for prepaid orders (#1956).

    ``cod`` True means pay on delivery (cash, or Mobile Money at the door): nothing is held.
    Missing or unreadable means we do not know, so no claim is made.
    """
    cod = payload.get("cod")
    if cod is False:
        return "<p>Your money is held safely by Convergeo until delivery.</p>"
    if cod is True:
        return "<p>You pay when your order arrives. Convergeo is not holding any money.</p>"
    return ""


def _display_order_id(payload: Mapping[str, Any]) -> str:
    """The order number people see in the apps (``2D9521A0``), never a full UUID."""
    value = str(
        payload.get("order_reference") or payload.get("order_id") or payload.get("entity_id") or ""
    )
    if len(value) == 36 and value.count("-") == 4:
        return value[:8].upper()
    return value


def _retry_line(payload: Mapping[str, Any]) -> str:
    url = str(payload.get("retry_url") or "")
    if not url:
        return "<p>You can try again from your orders in Convergeo.</p>"
    return f'<p><a href="{html.escape(url)}">Open your orders to try again</a></p>'


def _rfq_reply_body(payload: Mapping[str, Any]) -> str:
    """Buyer and shop wording for one template: the reader is whoever did not reply."""
    recipient = str(payload.get("recipient_id") or "")
    if recipient and recipient == str(payload.get("customer_id") or ""):
        return (
            "<p>A provider replied to your request.</p>"
            "<p>Open Convergeo and go to Product quotes in your account.</p>"
        )
    return (
        "<p>A customer replied to a request on your shop.</p>"
        "<p>Open the Convergeo vendor app and go to Quote requests.</p>"
    )


def _payout_hold_label(payload: Mapping[str, Any]) -> str:
    raw = str(payload.get("payout_hold_until") or "")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10] or "soon"
    if parsed.tzinfo is None:
        return raw[:10]
    return format_lusaka_datetime(parsed)


def _return_links(payload: dict[str, Any]) -> str:
    """One "Request a return" link per returnable item, named when there are several."""
    raw = payload.get("return_items")
    items = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    if not items:
        url = html.escape(f"{public_site_url()}/en/account/orders")
        return f'<p><a href="{url}">Request a return</a></p>'
    links = []
    for number, item in enumerate(items, start=1):
        label = "Request a return"
        if len(items) > 1:
            label += f": {item.get('title') or f'item {number}'}"
        url = html.escape(str(item.get("url") or ""))
        links.append(f'<p><a href="{url}">{html.escape(label)}</a></p>')
    return "".join(links)


def _report_by(payload: dict[str, Any]) -> str:
    """ "by Sunday 27 December 2026, 14:05 (Lusaka time)", rounded down to the minute."""
    try:
        deadline = datetime.fromisoformat(str(payload.get("report_deadline") or ""))
    except ValueError:
        return "as soon as you can"
    local = deadline.astimezone(ZoneInfo("Africa/Lusaka"))
    return f"by {local:%A} {local.day} {local:%B %Y, %H:%M} (Lusaka time)"


def render_email_html(
    template: str | None,
    *,
    locale: str = "en",
    payload: dict[str, Any],
) -> tuple[str, str, str, str]:
    """Render subject + HTML from i18n-keyed template registry.

    The subject carries the stream prefix, e.g. ``[Convergeo Order] Your Convergeo order ...``.
    """
    if not template or template not in EMAIL_TEMPLATES:
        raise UnknownEmailTemplateError(f"no email template for {template!r}")
    template_name = _effective_template(template, payload)
    locale_templates = EMAIL_TEMPLATES[template_name]
    strings = locale_templates.get(locale) or locale_templates["en"]

    # order_reference is what the lifecycle payloads actually carry (order_id/entity_id
    # are legacy fallbacks). All values are html-escaped; extra keys are harmless since
    # .format only consumes the placeholders present in the chosen template.
    vars_map = {
        "order_id": html.escape(_display_order_id(payload)),
        "amount": html.escape(_format_amount(payload)),
        "reason": html.escape(str(payload.get("reason") or "Please review your submission")),
        "tracking_info": html.escape(str(payload.get("tracking_info") or "")),
        "pickup_details": html.escape(str(payload.get("pickup_details") or "")),
        "product_title": html.escape(str(payload.get("product_title") or "your item")),
        "quantity": html.escape(str(payload.get("quantity") or "1")),
        "category": html.escape(str(payload.get("category") or "a service")),
        "service_area": html.escape(str(payload.get("service_area") or "your area")),
        "description_preview": html.escape(str(payload.get("description_preview") or "")),
        "track_url": html.escape(str(payload.get("track_url") or "")),
        "review_url": html.escape(str(payload.get("review_url") or "")),
        "quote_price": html.escape(_ngwee_field(payload, "quote_price_ngwee")),
        "import_title": html.escape(str(payload.get("title") or "your import request")),
        "import_total": html.escape(_ngwee_field(payload, "total_ngwee")),
        "refund_detail": html.escape(
            str(
                payload.get("refund_detail")
                or _ORDER_CANCELLED_PAYMENT_NEXT_STEP,
            )
        ),
        "retry_line": _retry_line(payload),
        "rfq_reply_body": _rfq_reply_body(payload),
        "event_title": html.escape(str(payload.get("event_title") or "your event")),
        "resolution_summary": html.escape(
            str(payload.get("resolution_summary") or "Open the app to see the outcome.")
        ),
        "destination_label": html.escape(
            str(payload.get("destination_label") or "Mobile Money number")
        ),
        "payout_fee_line": _payout_fee_line(payload),
        "pay_when": (
            "when you collect it"
            if payload.get("fulfilment") == "pickup"
            else "when it arrives"
        ),
        "payment_line": _confirmed_payment_line(payload),
        "report_by": html.escape(_report_by(payload)),
        "return_links": _return_links(payload),
        "report_url": html.escape(
            str(payload.get("report_url") or f"{public_site_url()}/en/account/orders")
        ),
        "delivered_word": "collected" if payload.get("fulfilment") == "pickup" else "delivered",
        "sent_amount": html.escape(_payout_sent_amount(payload)),
        "failure_hint": html.escape(
            str(payload.get("failure_hint") or "Please check your payout number in the vendor app.")
        ),
        "deposit": html.escape(_ngwee_field(payload, "deposit_ngwee")),
        "total": html.escape(_ngwee_field(payload, "total_job_ngwee")),
        "dispatch_message": "<br>".join(
            html.escape(line) for line in str(payload.get("dispatch_message") or "").splitlines()
        ),
    }
    order_ref = vars_map["order_id"]
    if len(order_ref) == 36 and order_ref.count("-") == 4:
        vars_map["order_id"] = order_ref[:8].upper()  # a bare UUID is unreadable in a subject
    msisdn_digits = "".join(ch for ch in str(payload.get("payout_msisdn") or "") if ch.isdigit())
    vars_map.update(
        {
            "status_label": html.escape(order_status_label(payload)),
            "venue": html.escape(str(payload.get("venue") or "see the Convergeo app")),
            "event_date": html.escape(str(payload.get("event_date") or "to be confirmed")),
            "note": html.escape(str(payload.get("note") or "")),
            "stock_qty": html.escape(
                str(payload.get("stock_qty") if "stock_qty" in payload else 0)
            ),
            "payout_last4": html.escape(msisdn_digits[-4:] or "----"),
            "hold_until": html.escape(_payout_hold_label(payload)),
        }
    )
    vars_map.update(
        {
            "nudge_step": html.escape(str(payload.get("nudge_step") or "open the vendor app")),
            "stale_days": html.escape(str(payload.get("stale_days") or 30)),
            "stale_count": html.escape(str(payload.get("stale_count") or 0)),
            "stale_titles": html.escape(str(payload.get("stale_titles") or "your listings")),
        }
    )
    if template_name == "product_not_accepted":
        vars_map["product_title"] = html.escape(str(payload.get("title") or "your product"))
    if template_name == "low_stock_alert":
        vars_map["product_title"] = html.escape(str(payload.get("title") or "your listing"))
    next_payout = payload.get("next_payout_ngwee")
    vars_map.update(
        {
            "shop_name": html.escape(str(payload.get("shop_name") or "your shop")),
            "digest_orders": html.escape(str(payload.get("orders") or 0)),
            "digest_sales": html.escape(_ngwee_field(payload, "sales_ngwee")),
            "digest_top_item": html.escape(str(payload.get("top_item") or "-")),
            "digest_followers": html.escape(str(payload.get("new_followers") or 0)),
            "digest_pending": html.escape(str(payload.get("pending_actions") or 0)),
            "digest_payout": (
                f"K{html.escape(_ngwee_field(payload, 'next_payout_ngwee'))}"
                if isinstance(next_payout, int)
                else "-"
            ),
        }
    )
    stream = email_stream_for(template_name)
    subject = f"{stream.subject_prefix} {strings['subject'].format(**vars_map)}"
    amount_major = _format_amount(payload)
    display_order_id = vars_map["order_id"]
    use_rich = _payload_supports_rich_order(template_name, payload)
    if use_rich:
        body = build_rich_order_email_html(
            template_name,
            order_id=display_order_id,
            amount_major=amount_major,
            payload=payload,
        )
    else:
        body = strings["body"].format(**vars_map)
    subject_key = strings["subject_key"]
    body_key = strings["body_key"]
    v2 = order_emails_v2_enabled()
    markup = build_order_jsonld(template, payload) if v2 else ""
    also_like = build_recommendations_html(template, payload) if v2 else ""
    support = (
        "Questions? Email support@vergeo5.com or call +260 761 359 005 "
        "(Monday to Saturday, 08:00 to 18:00)."
    )
    if use_rich:
        footer = (
            '<p style="margin:16px 0 0 0;color:#6b7280;font-size:12px;'
            'font-family:Arial,Helvetica,sans-serif;text-align:center">'
            f"{html.escape(RICH_ORDER_LABELS['footer'])}<br>{support}</p>"
        )
        wrapped = (
            '<div style="margin:0;padding:0;background:#f3f4f6;color:#1a1a1a">'
            f"{markup}{body}{also_like}{footer}"
            "</div>"
        )
    else:
        wrapped = (
            '<div style="font-family:DM Sans,Arial,sans-serif;color:#1a1a1a;max-width:560px">'
            f"{markup}{body}{also_like}"
            '<p style="color:#666;font-size:12px">Convergeo · shop at vergeo5.com</p>'
            '<p style="color:#666;font-size:12px">'
            f"{support}</p>"
            "</div>"
        )
    return subject, wrapped, subject_key, body_key


def render_email_plain_text(
    template: str | None,
    *,
    locale: str = "en",
    payload: dict[str, Any],
) -> str:
    """Plain-text part for multipart/alternative emails (Resend ``text`` field)."""
    if not template or template not in EMAIL_TEMPLATES:
        raise UnknownEmailTemplateError(f"no email template for {template!r}")
    order_id = _display_order_id(payload)
    amount_major = _format_amount(payload)
    template_name = _effective_template(template, payload)
    if _payload_supports_rich_order(template_name, payload):
        return build_rich_order_email_plain(
            template_name,
            order_id=order_id,
            amount_major=amount_major,
            payload=payload,
        )
    _, html_body, _, _ = render_email_html(template, locale=locale, payload=payload)
    return _plain_text_from_html_body(html_body)


_RESEND_TAG_INVALID = re.compile(r"[^A-Za-z0-9_-]")


def _resend_tag_value(value: str) -> str:
    """Resend tag names/values allow only ASCII letters, digits, underscore and dash.

    i18n keys like ``notifications.email.kyc.approved.subject`` contain dots and make
    Resend answer 422 validation_error, so map every other character to ``_``.
    """
    return _RESEND_TAG_INVALID.sub("_", value)[:256] or "unknown"


#: Emails that must not be sent twice by themselves (``delivered_email.py``).
_SEND_ONCE_TEMPLATES = frozenset({"order_delivered_report"})


def _maybe_accepted(status_code: int) -> bool:
    """Whether the provider may have taken the email despite this answer.

    A timeout or any server error, including the 52x codes of the network in front of
    Resend. A 429 is a plain refusal and is retried.
    """
    return status_code in {408, 499} or status_code >= 500


def _map_resend_error(status_code: int) -> FailureKind:
    if status_code in {400, 401, 403, 404, 422}:
        return FailureKind.PERMANENT
    if status_code in {429, 500, 502, 503, 504}:
        return FailureKind.RETRYABLE
    return FailureKind.RETRYABLE


def _mask_email_address(email: str) -> str:
    """Mask recipient for logs — never emit the full local-part."""
    normalized = email.strip()
    if not normalized or "@" not in normalized:
        return "***"
    local, _, domain = normalized.partition("@")
    if not local:
        masked_local = "***"
    elif len(local) == 1:
        masked_local = "*"
    else:
        masked_local = f"{local[0]}***"
    return f"{masked_local}@{domain}"


def _format_resend_error_detail(response: httpx.Response) -> str:
    """Build a short, scrubbed summary of Resend's error JSON (max 500 chars)."""
    status = response.status_code
    name = ""
    message = ""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            name = str(payload.get("name") or "").strip()
            message = str(payload.get("message") or "").strip()
    except (ValueError, TypeError):
        message = (response.text or "").strip()

    parts: list[str] = [f"status={status}"]
    if name:
        parts.append(f"name={name}")
    if message:
        parts.append(f"message={message}")
    detail = str(scrub("; ".join(parts)))
    if len(detail) > 500:
        return detail[:499] + "…"
    return detail


@dataclass
class ResendEmailAdapter:
    """Resend email ChannelAdapter with i18n-keyed HTML templates."""

    api_key: str
    sender_domain: str = DEFAULT_SENDER_DOMAIN
    reply_to: str = DEFAULT_REPLY_TO
    client: httpx.AsyncClient | None = None

    @classmethod
    def from_env(cls, *, client: httpx.AsyncClient | None = None) -> ResendEmailAdapter:
        api_key = os.environ.get(RESEND_API_KEY_ENV, "").strip()
        if not api_key:
            raise ValueError(f"{RESEND_API_KEY_ENV} is required")
        sender_domain = (
            os.environ.get(RESEND_SENDER_DOMAIN_ENV, "").strip() or DEFAULT_SENDER_DOMAIN
        )
        reply_to = os.environ.get(RESEND_REPLY_TO_ENV, "").strip() or DEFAULT_REPLY_TO
        return cls(api_key=api_key, sender_domain=sender_domain, reply_to=reply_to, client=client)

    async def send(self, message: OutboxMessage) -> SendResult:
        to = str(message.payload.get("email") or "").strip()
        if not to:
            # A row first queued for WhatsApp can carry a phone number in ``to``.
            other = str(message.payload.get("to") or "").strip()
            to = other if "@" in other else ""
        if not to:
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="missing email recipient",
                reason="email_recipient_missing",
            )

        # Price-drop / back-in-stock alerts; None unless switched on with live facts.
        alert = render_alert_email(message.template, message.payload)
        if not message.template or (alert is None and message.template not in EMAIL_TEMPLATES):
            # Never render an unknown template as a payment receipt to a real person.
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message=f"no email template for {message.template!r}",
                reason="email_template_missing",
            )

        locale = str(message.payload.get("locale") or "en")
        extra_parts: dict[str, Any] = {}
        if alert is not None:
            stream = email_stream_for(message.template)
            subject = f"{stream.subject_prefix} {alert.subject}"
            html_body = alert.html_body
            subject_key = f"notifications.email.{message.template}.subject"
            body_key = f"notifications.email.{message.template}.body"
            extra_parts = {"text": alert.text, "headers": alert.headers}
        else:
            subject, html_body, subject_key, body_key = render_email_html(
                message.template,
                locale=locale,
                payload=message.payload,
            )
            if order_emails_v2_enabled():
                extra_parts["text"] = render_email_plain_text(
                    message.template, locale=locale, payload=message.payload
                )

        owns_client = self.client is None
        http = self.client or httpx.AsyncClient(timeout=15.0)
        try:
            response = await http.post(
                RESEND_API_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": email_stream_for(message.template).sender(self.sender_domain),
                    "to": [to],
                    "reply_to": self.reply_to,
                    "subject": subject,
                    "html": html_body,
                    **extra_parts,
                    "tags": [
                        {
                            "name": "template",
                            "value": _resend_tag_value(message.template),
                        },
                        {"name": "subject_key", "value": _resend_tag_value(subject_key)},
                        {"name": "body_key", "value": _resend_tag_value(body_key)},
                    ],
                },
            )
            if response.status_code >= 400:
                failure_kind = _map_resend_error(response.status_code)
                if message.template in _SEND_ONCE_TEMPLATES and _maybe_accepted(
                    response.status_code
                ):
                    # A gateway or server gave up, not necessarily before taking the email.
                    failure_kind = FailureKind.UNCERTAIN
                error_detail = _format_resend_error_detail(response)
                logger.warning(
                    f"Resend send failed: {error_detail} to={_mask_email_address(to)}",
                    extra={
                        "channel": "email",
                        "template": message.template,
                        **dedupe_log_fields(message.dedupe_key),
                    },
                )
                return SendResult(
                    success=False,
                    failure_kind=failure_kind,
                    message=f"Resend HTTP {response.status_code}",
                    reason=f"resend_http_{response.status_code}",
                )

            logger.info(
                "Resend email sent",
                extra={
                    "channel": "email",
                    **dedupe_log_fields(message.dedupe_key),
                    "template": message.template,
                    "subject_key": subject_key,
                    "body_key": body_key,
                },
            )
            return SendResult(success=True)
        except httpx.TimeoutException as exc:
            return SendResult(
                success=False,
                failure_kind=transport_failure_kind(exc),
                message="Resend timeout",
                reason=transport_reason(exc),
            )
        except httpx.HTTPError as exc:
            return SendResult(
                success=False,
                failure_kind=transport_failure_kind(exc),
                message=str(exc),
                reason=transport_reason(exc),
            )
        finally:
            if owns_client:
                await http.aclose()


def build_email_adapter(*, client: httpx.AsyncClient | None = None) -> ChannelAdapter:
    return ResendEmailAdapter.from_env(client=client)
