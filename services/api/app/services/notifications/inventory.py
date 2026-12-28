"""Notification inventory: every transactional template, who gets it and on which channels.

This is the single audited list behind ``docs/ops/notification-inventory.md``. While SMS
and WhatsApp are off, a message reaches its recipient only through **email** (Resend,
branded Convergeo) and the **in-app bell**; the tests in ``tests/test_notification_inventory.py``
fail when a template is enqueued anywhere in the API without an entry here, or when an
entry lacks email copy / an in-app writer.

In-app rows are written either by the DB trigger on ``notification_outbox``
(``private.in_app_from_outbox`` and the dispute/ticket table triggers; ``db_trigger`` /
``table_trigger``) or by ``write_in_app`` below (``python``) for templates the trigger does
not cover. A pickup PIN is never copied into an in-app row or an email.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal

from app.logging import error_fields

logger = logging.getLogger(__name__)

Audience = Literal["customer", "vendor", "auto"]
InApp = Literal["db_trigger", "table_trigger", "python", "n/a"]
Kind = Literal["transactional", "operational", "marketing", "phone_only"]


@dataclass(frozen=True, slots=True)
class Entry:
    template: str
    audience: Audience | Literal["ops"]
    trigger: str
    kind: Kind = "transactional"
    in_app: InApp = "python"
    link_path: str | None = None


def _e(
    template: str,
    audience: Audience | Literal["ops"],
    trigger: str,
    in_app: InApp = "python",
    link_path: str | None = None,
    kind: Kind = "transactional",
) -> Entry:
    return Entry(template, audience, trigger, kind, in_app, link_path)


_OPS: Kind = "operational"
_PHONE: Kind = "phone_only"
_MKT: Kind = "marketing"

INVENTORY: tuple[Entry, ...] = (
    # --- Customer: orders and payments ------------------------------------------------
    _e("payment_received", "customer", "Payment confirmed", "python", "/account/orders"),
    _e("payment_failed", "customer", "Payment attempt failed", "db_trigger"),
    _e("order_placed", "customer", "Cash order placed", "db_trigger"),
    _e("order_confirmed", "customer", "Order confirmed", "db_trigger"),
    _e("order_status_changed", "customer", "Vendor moves the order status", "db_trigger"),
    _e("order_shipped", "customer", "Order shipped", "db_trigger"),
    _e(
        "order_ready_pickup", "customer", "Order ready for pickup (PIN on order page)", "db_trigger"
    ),
    _e("order_delivered", "customer", "Order delivered", "db_trigger"),
    # Email only: the bell for this event comes from the ``order_delivered`` row above.
    _e("order_delivered_report", "customer", "Goods delivered: report deadline", "n/a"),
    _e("order_completed", "customer", "Order completed", "db_trigger"),
    _e("order_cancelled", "customer", "Order cancelled", "db_trigger"),
    _e("order_refund_required", "customer", "Vendor cancels a paid order", "python"),
    _e("dispute_resolved", "customer", "Dispute resolved", "db_trigger"),
    _e("business_verified", "customer", "Business buyer verified", "python", "/account"),
    _e("business_rejected", "customer", "Business buyer rejected", "python", "/account"),
    # --- Customer: services, enquiries, events, tickets ------------------------------
    _e("rfq_quoted", "customer", "Provider sends a quote", "db_trigger"),
    _e("rfq_reply", "auto", "Counterparty replies on a request", "python"),
    _e("rfq_expired", "customer", "Request expired with no quote", "python"),
    _e("enquiry_reply", "customer", "Seller replies to a question", "python", "/account/enquiries"),
    _e("event_cancelled", "customer", "Event cancelled", "python", "/account/tickets"),
    _e(
        "event_schedule_changed",
        "customer",
        "Event date/venue changed",
        "python",
        "/account/tickets",
    ),
    _e("ticket_issued", "customer", "Tickets issued", "table_trigger"),
    _e("flag_dismissed", "customer", "Admin dismisses the user's report", "python"),
    # --- Vendor: orders and money -----------------------------------------------------
    _e("vendor_new_order", "vendor", "New order placed", "db_trigger"),
    _e("service_quote_accepted", "vendor", "Customer accepts a quote", "db_trigger"),
    _e("rfq_opened", "vendor", "Customer opens a request", "db_trigger"),
    _e("rfq_job_broadcast", "vendor", "Job matches the vendor's category", "db_trigger"),
    _e("enquiry_opened", "vendor", "Customer asks a question", "python", "/enquiries"),
    _e("product_question_asked", "vendor", "Customer asks a product question", "python"),
    _e("review_received", "vendor", "Customer leaves a review", "python"),
    _e("return-vendor-action-required", "vendor", "Customer starts a return", "python"),
    _e("dispute_opened", "vendor", "Dispute opened on the vendor's order", "table_trigger"),
    _e("payout_sent", "vendor", "Payout sent", "db_trigger"),
    _e("payout_failed", "vendor", "Payout failed", "db_trigger"),
    _e("payout_held", "vendor", "Payout held (name mismatch)", "python"),
    _e("payout_method_changed", "vendor", "Payout number changed", "python"),
    _e("low_stock_alert", "vendor", "Tracked stock at or below threshold", "python"),
    _e("import_quote_ready", "vendor", "Import landed-cost quote ready", "n/a"),
    # --- Vendor: verification and account standing -------------------------------------
    _e("kyc_under_review", "vendor", "KYC review started", "python", "/onboarding/status"),
    _e("kyc_approved", "vendor", "KYC approved", "db_trigger"),
    _e("kyc_rejected", "vendor", "KYC rejected", "db_trigger"),
    _e(
        "kyc_resubmit_requested",
        "vendor",
        "KYC documents requested",
        "python",
        "/onboarding/status",
    ),
    _e("kyc_suspended", "vendor", "KYC suspended", "python", "/onboarding/status"),
    _e("kyc_revoked", "vendor", "KYC revoked", "python", "/onboarding/status"),
    _e("listing_unpublished", "vendor", "Moderation: listing unpublished", "python"),
    _e("listing_removed", "vendor", "Moderation: listing removed", "python"),
    _e(
        "product_not_accepted",
        "vendor",
        "Moderation: new product not accepted",
        "python",
        "/listings",
    ),
    _e("review_removed", "vendor", "Moderation: review removed", "python"),
    _e("vendor_warned", "vendor", "Moderation: warning", "python"),
    _e("vendor_suspended", "vendor", "Moderation: suspension", "python"),
    _e("clip_approved", "vendor", "Video clip approved", "python"),
    _e("clip_rejected", "vendor", "Video clip rejected", "python"),
    _e("clip_taken_down", "vendor", "Video clip taken down", "python"),
    _e("intake_approved", "vendor", "Intake product approved (pilot flag off)", "python"),
    _e("intake_changes_requested", "vendor", "Intake changes requested (flag off)", "python"),
    _e("intake_rejected", "vendor", "Intake rejected (flag off)", "python"),
    _e("vendor_weekly_digest", "vendor", "Weekly digest", "db_trigger", kind=_MKT),
    # --- Not reachable by email: phone number only, no account -------------------------
    _e("gift_ready_pickup", "ops", "Gift pickup PIN to the recipient's phone", "n/a", kind=_PHONE),
    _e("gift_recipient_notice", "ops", "Gift notice to the recipient's phone", "n/a", kind=_PHONE),
    _e("ticket_transfer_invite", "ops", "Ticket transfer invite to a phone", "n/a", kind=_PHONE),
    _e(
        "otp_login",
        "ops",
        "Login code (Supabase Auth sends email codes itself)",
        "n/a",
        kind=_PHONE,
    ),
    _e("compliance_confirmation", "ops", "STOP/opt-out reply to WhatsApp", "n/a", kind=_PHONE),
    _e("wa_session_text", "ops", "Reply inside a vendor's open WhatsApp chat", "n/a", kind=_PHONE),
    # --- Operational: sent to the founder/ops or recorded only -----------------------
    _e("courier_dispatch_request", "ops", "Courier job message", "n/a", kind=_OPS),
    _e("dispatch_stale_alert", "ops", "Courier did not accept", "n/a", kind=_OPS),
    _e("vendor_order_unconfirmed_alert", "ops", "Vendor slow to confirm", "n/a", kind=_OPS),
    _e("admin_cod_confirm_call", "ops", "Cash order needs a confirmation call", "n/a", kind=_OPS),
    _e("admin_refund_owed", "ops", "Refund owed on a cancelled paid order", "n/a", kind=_OPS),
    _e("payout_failure_alert", "ops", "Founder alert via n8n email", "n/a", kind=_OPS),
    _e("admin_order_support_request", "ops", "Shopper problem report to support", "n/a", kind=_OPS),
    _e("admin-support-reply", "ops", "Admin support reply", "n/a", kind=_OPS),
    _e("beta_feedback", "ops", "Beta feedback to the team", "n/a", kind=_OPS),
    # --- Marketing: consent + quiet hours, not part of the never-silent set -------------
    _e("points_earned", "customer", "Loyalty points", "db_trigger", kind=_MKT),
    _e("birthday_greeting", "customer", "Birthday offer", "db_trigger", kind=_MKT),
    _e("price_drop_alert", "customer", "Saved item price drop", "n/a", kind=_MKT),
    _e("back_in_stock_alert", "customer", "Saved item restocked", "n/a", kind=_MKT),
    _e("saved_search_alert", "customer", "Saved search match", "n/a", kind=_MKT),
    _e("review_request", "customer", "Review nudge", "n/a", kind=_MKT),
    _e("abandoned_cart_recovery", "customer", "Cart nudge", "n/a", kind=_MKT),
    _e("kyc_nudge", "vendor", "Verification nudge", "n/a", kind=_MKT),
    _e("vendor_onboarding_nudge", "vendor", "Onboarding next-step nudge", "n/a", kind=_MKT),
    _e("stale_listing_alert", "vendor", "Stale listing refresh nudge", "n/a", kind=_MKT),
)

BY_TEMPLATE: dict[str, Entry] = {entry.template: entry for entry in INVENTORY}

# Templates that must have email copy (everything a person receives as a transactional).
EMAIL_REQUIRED: frozenset[str] = frozenset(
    e.template for e in INVENTORY if e.kind == "transactional"
)

# Payload keys that name the recipient user, in priority order.
_RECIPIENT_KEYS = (
    "recipient_id",
    "owner_user_id",
    "recipient_user_id",
    "reporter_user_id",
)


def recipient_user_id(client: Any, template: str | None, payload: dict[str, Any]) -> str | None:
    """Best user id to notify: explicit keys first, then by the template's audience."""
    for key in _RECIPIENT_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value and value != "founder":
            return value
    entry = BY_TEMPLATE.get(template or "")
    audience = entry.audience if entry else None
    if audience == "customer" and payload.get("customer_id"):
        return str(payload["customer_id"])
    if audience in ("vendor", "auto") and payload.get("vendor_id") and client is not None:
        return _vendor_owner(client, str(payload["vendor_id"]))
    return None


def _vendor_owner(client: Any, vendor_id: str) -> str | None:
    try:
        response = (
            client.table("vendors")
            .select("owner_user_id")
            .eq("id", vendor_id)
            .maybe_single()
            .execute()
        )
        data = getattr(response, "data", None)
        if isinstance(data, list):
            data = data[0] if data else None
        owner = data.get("owner_user_id") if isinstance(data, dict) else None
        return str(owner) if owner else None
    except Exception:
        logger.debug("vendor owner lookup failed", extra=error_fields())
        return None


def _type_for(template: str) -> str:
    return template.replace("-", "_")


#: Where a tap on a python-written notice goes when the table above gives no path.
#: Paths are inside the recipient's own app (customer or vendor).
_IN_APP_LINKS: dict[str, str] = {
    "review_received": "/reviews",
    "review_removed": "/reviews",
    "return-vendor-action-required": "/returns",
    "product_question_asked": "/questions",
    "low_stock_alert": "/listings",
    "listing_removed": "/listings",
    "listing_unpublished": "/listings",
    "clip_approved": "/clips",
    "clip_rejected": "/clips",
    "clip_taken_down": "/clips",
    "payout_held": "/payouts",
    "payout_method_changed": "/payouts",
    "rfq_expired": "/account/jobs",
}


def in_app_spec(
    template: str | None, payload: dict[str, Any], recipient_id: str
) -> dict[str, Any] | None:
    """Row for ``in_app_notifications`` (minus dedupe_key) or ``None`` if not python-written."""
    entry = BY_TEMPLATE.get(template or "")
    if entry is None or entry.in_app != "python" or not template:
        return None
    audience = entry.audience
    if audience == "auto":
        audience = "customer" if str(payload.get("customer_id") or "") == recipient_id else "vendor"
    params: dict[str, Any] = {}
    order_id = payload.get("order_id")
    if isinstance(order_id, str) and order_id:
        params["ref"] = order_id[:8].upper()
    title = payload.get("event_title")
    if isinstance(title, str) and title:
        params["title"] = title[:120]
    if template == "product_not_accepted":
        # The bell must say which product and why: the listing is gone, so the link alone
        # cannot show it.
        # Kept short: the table limits params to 1024 bytes and Chinese text is 3 bytes a letter.
        product = payload.get("title")
        params["title"] = product[:60] if isinstance(product, str) and product else "a product"
        note = payload.get("note")
        params["note"] = note[:120] if isinstance(note, str) else ""
    link = entry.link_path or _IN_APP_LINKS.get(template)
    if template == "rfq_reply":
        link = "/account/quotes" if audience == "customer" else "/rfq"
    if template in ("order_refund_required",) and isinstance(order_id, str) and order_id:
        link = f"/account/orders/{order_id}"
    return {
        "recipient_user_id": recipient_id,
        "audience": audience,
        "type": _type_for(template),
        "i18n_key": f"notifications.inApp.{audience}.{_type_for(template)}",
        "params": params,
        "link_path": link,
    }


def write_in_app(
    client: Any,
    *,
    template: str | None,
    dedupe_key: str,
    payload: dict[str, Any],
) -> bool:
    """Idempotently write the in-app row for a python-written template. Never raises."""
    try:
        recipient = recipient_user_id(client, template, payload)
        if not recipient:
            return False
        spec = in_app_spec(template, payload, recipient)
        if spec is None:
            return False
        # event:entity (channel dropped) so email/sms fallback rows share one in-app row.
        stable_key = ":".join(dedupe_key.split(":")[:-1]) or dedupe_key
        client.table("in_app_notifications").insert(
            {**spec, "dedupe_key": stable_key[:200]}
        ).execute()
        return True
    except Exception as exc:
        if getattr(exc, "code", None) != "23505":  # unique violation = already written
            logger.warning("in-app write failed for %s", template, extra=error_fields())
        return False
