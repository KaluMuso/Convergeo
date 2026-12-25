"""WhatsApp Cloud API template registry — variable mapping and payload builder."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from app.core.site_url import public_site_url
from app.schemas.base import parse_ngwee

WhatsAppTemplateId = Literal[
    "order_confirmed",
    "payment_received",
    "order_shipped",
    "order_ready_pickup",
    "order_delivered",
    "vendor_new_order",
    "otp_login",
    "rfq_job_broadcast",
    "rfq_opened",
    "rfq_reply",
    "rfq_quoted",
    "service_quote_accepted",
    "compliance_confirmation",
    "event_cancelled",
    "event_schedule_changed",
    "courier_dispatch_request",
    "dispatch_stale_alert",
    "order_cancelled",
    "payment_failed",
    "order_completed",
    "ticket_issued",
    "dispute_opened",
    "dispute_resolved",
    "payout_sent",
    "payout_failed",
    "refund_sent",
    "points_earned",
    "vendor_weekly_digest",
    "vendor_order_unconfirmed_alert",
    "gift_recipient_notice",
    "gift_ready_pickup",
    "birthday_greeting",
]

SUPPORTED_LOCALES = frozenset({"en", "bem", "nya"})

# Meta Graph API language codes per Convergeo locale slot.
META_LANGUAGE_CODES: dict[str, str] = {
    "en": "en",
    "bem": "bem_ZM",
    "nya": "nya_ZM",
}

# Env var names for per-number token configuration (no literals in code).
WHATSAPP_TOKEN_ENV = "WHATSAPP_TOKEN"
WHATSAPP_ACCESS_TOKEN_ENV = "WHATSAPP_ACCESS_TOKEN"
WHATSAPP_PHONE_NUMBER_ID_ENV = "WHATSAPP_PHONE_NUMBER_ID"
WHATSAPP_API_VERSION_ENV = "WHATSAPP_API_VERSION"
DEFAULT_API_VERSION = "v23.0"


class TemplateRenderError(ValueError):
    """Raised when outbox payload cannot be mapped to a WhatsApp template."""


class CloudApiTemplatePayload(TypedDict):
    messaging_product: str
    to: str
    type: str
    template: dict[str, Any]


@dataclass(frozen=True, slots=True)
class RenderedWhatsAppTemplate:
    template_id: WhatsAppTemplateId
    meta_template_name: str
    language_code: str
    to_e164: str
    body_parameters: tuple[str, ...]
    button_parameters: tuple[str, ...] = ()
    phone_number_id_env: str = WHATSAPP_PHONE_NUMBER_ID_ENV
    token_env: str = WHATSAPP_TOKEN_ENV


def format_k(ngwee: int) -> str:
    """formatK-equivalent: integer ngwee → ``K1,234.56`` (en-ZM grouping, no float)."""
    validated = parse_ngwee(ngwee)
    negative = validated < 0
    absolute = abs(validated)
    major_units = absolute // 100
    minor_units = absolute % 100
    formatted = f"{major_units:,}.{minor_units:02d}"
    return f"-K{formatted}" if negative else f"K{formatted}"


def _require_str(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        msg = f"payload[{key!r}] must be a non-empty string"
        raise TemplateRenderError(msg)
    return value.strip()


def _require_int(payload: Mapping[str, Any], key: str) -> int:
    value = payload.get(key)
    if value is None:
        msg = f"payload[{key!r}] is required"
        raise TemplateRenderError(msg)
    return parse_ngwee(value)


def _locale(payload: Mapping[str, Any]) -> str:
    raw = payload.get("locale", "en")
    if not isinstance(raw, str):
        msg = "payload['locale'] must be a string"
        raise TemplateRenderError(msg)
    locale = raw.strip().lower()
    if locale not in SUPPORTED_LOCALES:
        # The storefront also ships in languages (fr, zh) that have no approved
        # WhatsApp template. English reaches the recipient; refusing to render
        # dropped every WhatsApp notification for those accounts.
        return "en"
    return locale


def _localized_slot(payload: Mapping[str, Any], key: str, *, fallback: str) -> str:
    """Return a pre-localized i18n slot from payload, or the EN fallback."""
    slots = payload.get("i18n_slots")
    if isinstance(slots, Mapping):
        value = slots.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _map_order_confirmed(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        format_k(_require_int(payload, "total_ngwee")),
        _require_str(payload, "track_url"),
    )


ORDER_TEMPLATES_V2_ENV = "WHATSAPP_ORDER_TEMPLATES_V2"


def order_templates_v2_enabled() -> bool:
    """Meta must approve ``order_accepted`` / ``out_for_delivery`` first; default OFF."""
    return os.environ.get(ORDER_TEMPLATES_V2_ENV, "").strip().lower() == "true"


def _str_or(payload: Mapping[str, Any], key: str, fallback: str) -> str:
    value = payload.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _map_order_accepted(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # {{1}} order ref, {{2}} shop name, {{3}} track URL (docs/ops/whatsapp-templates.md).
    return (
        _require_str(payload, "order_reference"),
        _str_or(payload, "vendor_name", "the shop"),
        _require_str(payload, "track_url"),
    )


def _map_out_for_delivery(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # {{1}} order ref, {{2}} delivery note, {{3}} track URL.
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "tracking_info"),
        _str_or(payload, "track_url", f"{public_site_url()}/en/account/orders"),
    )


# Same events, new wording (King 19 Dec, option B): used only when the V2 switch is on.
_V2_TEMPLATES: dict[str, tuple[str, Callable[[Mapping[str, Any]], tuple[str, ...]]]] = {
    "order_confirmed": ("order_accepted", _map_order_accepted),
    "order_shipped": ("out_for_delivery", _map_out_for_delivery),
}


def _map_payment_received(payload: Mapping[str, Any]) -> tuple[str, ...]:
    amount = format_k(_require_int(payload, "amount_ngwee"))
    order_ref = _require_str(payload, "order_reference")
    locale = _locale(payload)
    trust_line = _localized_slot(
        payload,
        "trust_narrative",
        fallback=(
            f"Your {amount} is held safely by Convergeo until delivery."
            if locale == "en"
            else f"Your {amount} is held safely by Convergeo until delivery."
        ),
    )
    return (trust_line, order_ref)


def _map_order_shipped(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "tracking_info"),
    )


def _map_order_ready_pickup(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "pickup_details"),
    )


def _map_order_delivered(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "review_url"),
    )


def _map_vendor_new_order(payload: Mapping[str, Any]) -> tuple[str, ...]:
    qty = payload.get("quantity")
    if not isinstance(qty, int) or qty < 1:
        msg = "payload['quantity'] must be a positive integer"
        raise TemplateRenderError(msg)
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "product_title"),
        str(qty),
    )


def _map_otp_login(payload: Mapping[str, Any]) -> tuple[str, ...]:
    code = _require_str(payload, "otp_code")
    if not code.isdigit() or len(code) < 4:
        msg = "payload['otp_code'] must be a numeric OTP string"
        raise TemplateRenderError(msg)
    return (code,)


def _map_rfq_job_broadcast(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # Provider RFQ broadcast: category (required), plus service area and a short
    # description preview. The latter two fall back to non-empty text because Meta
    # rejects template sends with empty body parameters.
    category = _require_str(payload, "category")
    area = payload.get("service_area")
    area_str = area.strip() if isinstance(area, str) and area.strip() else "Zambia"
    preview = payload.get("description_preview")
    preview_str = (
        preview.strip() if isinstance(preview, str) and preview.strip() else "New job request"
    )
    return (category, area_str, preview_str)


def _map_rfq_thread(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # Thread notifications deliberately keep free-text messages off WhatsApp.
    # Opened/reply templates are static: the app is the authenticated place to
    # identify and read a conversation, so no opaque ids or contacts leave it.
    return ()


def _map_rfq_quoted(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (format_k(_require_int(payload, "quote_price_ngwee")),)


def _map_service_quote_accepted(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # Provider-facing: their quote was accepted. Body params are the deposit secured
    # in Convergeo escrow and the total job value — both integer ngwee (no float), so a
    # malformed/absent amount raises TemplateRenderError and the send fails
    # deterministically rather than sending a wrong figure.
    deposit = format_k(_require_int(payload, "deposit_ngwee"))
    total = format_k(_require_int(payload, "total_job_ngwee"))
    return (deposit, total)


def _map_compliance_confirmation(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (_require_str(payload, "confirmation_body"),)


def _map_event_cancelled(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "event_title"),
        _require_str(payload, "event_date"),
        _require_str(payload, "refund_detail"),
    )


def _map_event_schedule_changed(payload: Mapping[str, Any]) -> tuple[str, ...]:
    venue = payload.get("venue")
    venue_str = venue.strip() if isinstance(venue, str) and venue.strip() else "See the app"
    return (
        _require_str(payload, "event_title"),
        _require_str(payload, "event_date"),
        venue_str,
    )


def _map_courier_dispatch_request(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # Courier pickup request (courier dispatch v1). Every slot is pre-rendered to a
    # single line by app.services.dispatch.message (Meta rejects newlines in body
    # params); the COD slot already carries formatK-equivalent text from integer
    # ngwee. Missing slots raise so a half-built job never reaches a rider.
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "pickup_line"),
        _require_str(payload, "dropoff_line"),
        _require_str(payload, "items_line"),
        _require_str(payload, "cod_line"),
        _require_str(payload, "contacts_line"),
    )


def _map_dispatch_stale_alert(payload: Mapping[str, Any]) -> tuple[str, ...]:
    minutes = payload.get("minutes_waiting")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
        msg = "payload['minutes_waiting'] must be a non-negative integer"
        raise TemplateRenderError(msg)
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "courier_name"),
        str(minutes),
    )


def _optional_str(payload: Mapping[str, Any], key: str, *, fallback: str) -> str:
    """Single-line optional slot; Meta rejects empty body parameters and newlines."""
    value = payload.get(key)
    if isinstance(value, str) and value.strip():
        return " ".join(value.split())
    return fallback


def _map_order_cancelled(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        _optional_str(
            payload,
            "refund_detail",
            fallback="If you already paid, Convergeo will handle your refund and keep you updated.",
        ),
    )


def _map_refund_sent(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """{{1}} refund amount, {{2}} order reference, {{3}} destination label."""
    return (
        format_k(_require_int(payload, "amount_ngwee")),
        _require_str(payload, "order_reference"),
        _optional_str(payload, "destination_label", fallback="your Mobile Money number"),
    )


def _map_payment_failed(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        format_k(_require_int(payload, "amount_ngwee")),
        _optional_str(payload, "retry_url", fallback="your orders in the Convergeo app"),
    )


def _map_order_completed(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        _optional_str(payload, "order_url", fallback="the Convergeo app"),
    )


def _map_ticket_issued(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "event_title"),
        _optional_str(payload, "ticket_url", fallback="My tickets in the Convergeo app"),
    )


def _map_dispute_opened(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # Vendor-facing. The reason text stays in the app (free text, possibly sensitive).
    return (_require_str(payload, "order_reference"),)


def _map_dispute_resolved(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "order_reference"),
        _optional_str(payload, "resolution_summary", fallback="Open the app to see the outcome."),
    )


def _map_payout_sent(payload: Mapping[str, Any]) -> tuple[str, ...]:
    """{{1}} gross payout, {{2}} Lenco transfer fee, {{3}} net sent, {{4}} destination.

    Fee 0 (platform absorbs it) renders K0.00 and net equals gross.
    """
    gross = _require_int(payload, "amount_ngwee")
    fee = payload.get("fee_ngwee")
    fee_ngwee = fee if isinstance(fee, int) and not isinstance(fee, bool) and fee > 0 else 0
    net = payload.get("net_ngwee")
    net_ngwee = net if isinstance(net, int) and not isinstance(net, bool) else gross - fee_ngwee
    return (
        format_k(gross),
        format_k(fee_ngwee),
        format_k(net_ngwee),
        _optional_str(payload, "destination_label", fallback="Mobile Money number"),
    )


def _map_payout_failed(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        format_k(_require_int(payload, "amount_ngwee")),
        _optional_str(
            payload,
            "failure_hint",
            fallback="Please check your payout number in the vendor app.",
        ),
    )


def _non_negative_int(payload: Mapping[str, Any], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        msg = f"payload[{key!r}] must be a non-negative integer"
        raise TemplateRenderError(msg)
    return value


def _map_points_earned(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # "You earned {{1}} points. You now have {{2}}. At {{3}} you unlock a reward coupon."
    return (
        str(_non_negative_int(payload, "points")),
        str(_non_negative_int(payload, "balance")),
        str(_non_negative_int(payload, "threshold")),
    )


def _map_vendor_weekly_digest(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # "Your week, {{1}}: {{2}} orders, {{3}} in sales. Top item: {{4}}.
    #  {{5}} new followers. {{6}} actions waiting. Next payout: {{7}}."
    payout = payload.get("next_payout_ngwee")
    top = payload.get("top_item")
    return (
        _require_str(payload, "shop_name"),
        str(_non_negative_int(payload, "orders")),
        format_k(_require_int(payload, "sales_ngwee")),
        top.strip() if isinstance(top, str) and top.strip() else "-",
        str(_non_negative_int(payload, "new_followers")),
        str(_non_negative_int(payload, "pending_actions")),
        format_k(parse_ngwee(payout)) if payout is not None else "-",
    )


def _map_vendor_order_unconfirmed_alert(payload: Mapping[str, Any]) -> tuple[str, ...]:
    minutes = payload.get("minutes_waiting")
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
        msg = "payload['minutes_waiting'] must be a non-negative integer"
        raise TemplateRenderError(msg)
    return (
        _require_str(payload, "order_reference"),
        _require_str(payload, "vendor_name"),
        str(minutes),
    )


def _map_gift_recipient_notice(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # One message to the gift recipient (ECT Act s.65: a single unsolicited
    # message, naming the sender). The Meta template carries the opt-out line.
    return (
        _require_str(payload, "recipient_name"),
        _require_str(payload, "sender_name"),
        _require_str(payload, "shop_name"),
    )


def _map_gift_ready_pickup(payload: Mapping[str, Any]) -> tuple[str, ...]:
    # Sent to the RECIPIENT's phone only; the payer never receives the PIN.
    return (
        _require_str(payload, "shop_name"),
        _require_str(payload, "pickup_pin"),
    )


def _map_birthday_greeting(payload: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        _require_str(payload, "coupon_code"),
        format_k(_require_int(payload, "amount_ngwee")),
        format_k(_require_int(payload, "min_spend_ngwee")),
        str(_require_int(payload, "valid_days")),
    )


@dataclass(frozen=True, slots=True)
class WhatsAppTemplateDefinition:
    template_id: WhatsAppTemplateId
    meta_template_name: str
    map_variables: Callable[[Mapping[str, Any]], tuple[str, ...]]
    has_copy_code_button: bool = False


WHATSAPP_TEMPLATES: dict[WhatsAppTemplateId, WhatsAppTemplateDefinition] = {
    "order_confirmed": WhatsAppTemplateDefinition(
        template_id="order_confirmed",
        meta_template_name="order_confirmed",
        map_variables=_map_order_confirmed,
    ),
    "payment_received": WhatsAppTemplateDefinition(
        template_id="payment_received",
        meta_template_name="payment_received",
        map_variables=_map_payment_received,
    ),
    "order_shipped": WhatsAppTemplateDefinition(
        template_id="order_shipped",
        meta_template_name="order_shipped",
        map_variables=_map_order_shipped,
    ),
    "order_ready_pickup": WhatsAppTemplateDefinition(
        template_id="order_ready_pickup",
        meta_template_name="order_ready_pickup",
        map_variables=_map_order_ready_pickup,
    ),
    "order_delivered": WhatsAppTemplateDefinition(
        template_id="order_delivered",
        meta_template_name="order_delivered",
        map_variables=_map_order_delivered,
    ),
    "vendor_new_order": WhatsAppTemplateDefinition(
        template_id="vendor_new_order",
        meta_template_name="vendor_new_order",
        map_variables=_map_vendor_new_order,
    ),
    "otp_login": WhatsAppTemplateDefinition(
        template_id="otp_login",
        meta_template_name="otp_login",
        map_variables=_map_otp_login,
        has_copy_code_button=True,
    ),
    "rfq_job_broadcast": WhatsAppTemplateDefinition(
        template_id="rfq_job_broadcast",
        meta_template_name="rfq_job_broadcast",
        map_variables=_map_rfq_job_broadcast,
    ),
    "rfq_opened": WhatsAppTemplateDefinition(
        template_id="rfq_opened",
        meta_template_name="rfq_opened",
        map_variables=_map_rfq_thread,
    ),
    "rfq_reply": WhatsAppTemplateDefinition(
        template_id="rfq_reply",
        meta_template_name="rfq_reply",
        map_variables=_map_rfq_thread,
    ),
    "rfq_quoted": WhatsAppTemplateDefinition(
        template_id="rfq_quoted",
        meta_template_name="rfq_quoted",
        map_variables=_map_rfq_quoted,
    ),
    "service_quote_accepted": WhatsAppTemplateDefinition(
        template_id="service_quote_accepted",
        meta_template_name="service_quote_accepted",
        map_variables=_map_service_quote_accepted,
    ),
    "compliance_confirmation": WhatsAppTemplateDefinition(
        template_id="compliance_confirmation",
        meta_template_name="compliance_confirmation",
        map_variables=_map_compliance_confirmation,
    ),
    "event_cancelled": WhatsAppTemplateDefinition(
        template_id="event_cancelled",
        meta_template_name="event_cancelled",
        map_variables=_map_event_cancelled,
    ),
    "event_schedule_changed": WhatsAppTemplateDefinition(
        template_id="event_schedule_changed",
        meta_template_name="event_schedule_changed",
        map_variables=_map_event_schedule_changed,
    ),
    "courier_dispatch_request": WhatsAppTemplateDefinition(
        template_id="courier_dispatch_request",
        meta_template_name="courier_dispatch_request",
        map_variables=_map_courier_dispatch_request,
    ),
    "dispatch_stale_alert": WhatsAppTemplateDefinition(
        template_id="dispatch_stale_alert",
        meta_template_name="dispatch_stale_alert",
        map_variables=_map_dispatch_stale_alert,
    ),
    "order_cancelled": WhatsAppTemplateDefinition(
        template_id="order_cancelled",
        meta_template_name="order_cancelled",
        map_variables=_map_order_cancelled,
    ),
    "payment_failed": WhatsAppTemplateDefinition(
        template_id="payment_failed",
        meta_template_name="payment_failed",
        map_variables=_map_payment_failed,
    ),
    "order_completed": WhatsAppTemplateDefinition(
        template_id="order_completed",
        meta_template_name="order_completed",
        map_variables=_map_order_completed,
    ),
    "ticket_issued": WhatsAppTemplateDefinition(
        template_id="ticket_issued",
        meta_template_name="ticket_issued",
        map_variables=_map_ticket_issued,
    ),
    "dispute_opened": WhatsAppTemplateDefinition(
        template_id="dispute_opened",
        meta_template_name="dispute_opened",
        map_variables=_map_dispute_opened,
    ),
    "dispute_resolved": WhatsAppTemplateDefinition(
        template_id="dispute_resolved",
        meta_template_name="dispute_resolved",
        map_variables=_map_dispute_resolved,
    ),
    "payout_sent": WhatsAppTemplateDefinition(
        template_id="payout_sent",
        meta_template_name="payout_sent",
        map_variables=_map_payout_sent,
    ),
    "refund_sent": WhatsAppTemplateDefinition(
        template_id="refund_sent",
        meta_template_name="refund_sent",
        map_variables=_map_refund_sent,
    ),
    "payout_failed": WhatsAppTemplateDefinition(
        template_id="payout_failed",
        meta_template_name="payout_failed",
        map_variables=_map_payout_failed,
    ),
    "points_earned": WhatsAppTemplateDefinition(
        template_id="points_earned",
        meta_template_name="points_earned",
        map_variables=_map_points_earned,
    ),
    "vendor_weekly_digest": WhatsAppTemplateDefinition(
        template_id="vendor_weekly_digest",
        meta_template_name="vendor_weekly_digest",
        map_variables=_map_vendor_weekly_digest,
    ),
    "vendor_order_unconfirmed_alert": WhatsAppTemplateDefinition(
        template_id="vendor_order_unconfirmed_alert",
        meta_template_name="vendor_order_unconfirmed_alert",
        map_variables=_map_vendor_order_unconfirmed_alert,
    ),
    "gift_recipient_notice": WhatsAppTemplateDefinition(
        template_id="gift_recipient_notice",
        meta_template_name="gift_recipient_notice",
        map_variables=_map_gift_recipient_notice,
    ),
    "gift_ready_pickup": WhatsAppTemplateDefinition(
        template_id="gift_ready_pickup",
        meta_template_name="gift_ready_pickup",
        map_variables=_map_gift_ready_pickup,
    ),
    "birthday_greeting": WhatsAppTemplateDefinition(
        template_id="birthday_greeting",
        meta_template_name="birthday_greeting",
        map_variables=_map_birthday_greeting,
        has_copy_code_button=True,
    ),
}


def render_whatsapp_template(
    template_id: str,
    payload: Mapping[str, Any],
) -> RenderedWhatsAppTemplate:
    """Map an outbox template id + payload to rendered Cloud API parameters."""
    if template_id not in WHATSAPP_TEMPLATES:
        msg = f"unknown WhatsApp template: {template_id!r}"
        raise TemplateRenderError(msg)

    definition = WHATSAPP_TEMPLATES[template_id]
    locale = _locale(payload)
    to_e164 = _require_str(payload, "to")
    meta_template_name = definition.meta_template_name
    map_variables = definition.map_variables
    if template_id in _V2_TEMPLATES and order_templates_v2_enabled():
        meta_template_name, map_variables = _V2_TEMPLATES[template_id]
    body_parameters = map_variables(payload)
    button_parameters: tuple[str, ...] = ()
    if definition.has_copy_code_button and body_parameters:
        button_parameters = (body_parameters[0],)

    token_env = WHATSAPP_TOKEN_ENV
    if isinstance(payload.get("token_env"), str) and payload["token_env"].strip():
        token_env = payload["token_env"].strip()

    phone_env = WHATSAPP_PHONE_NUMBER_ID_ENV
    phone_number_id_env = payload.get("phone_number_id_env")
    if isinstance(phone_number_id_env, str) and phone_number_id_env.strip():
        phone_env = phone_number_id_env.strip()

    return RenderedWhatsAppTemplate(
        template_id=definition.template_id,
        meta_template_name=meta_template_name,
        language_code=META_LANGUAGE_CODES[locale],
        to_e164=to_e164,
        body_parameters=body_parameters,
        button_parameters=button_parameters,
        phone_number_id_env=phone_env,
        token_env=token_env,
    )


def build_cloud_api_template(rendered: RenderedWhatsAppTemplate) -> CloudApiTemplatePayload:
    """Build the WhatsApp Cloud API ``messages`` POST body for a template send."""
    components: list[dict[str, Any]] = []
    if rendered.body_parameters:
        components.append(
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": value} for value in rendered.body_parameters
                ],
            }
        )
    if rendered.button_parameters:
        components.append(
            {
                "type": "button",
                "sub_type": "url",
                "index": "0",
                "parameters": [
                    {"type": "text", "text": value} for value in rendered.button_parameters
                ],
            }
        )

    template: dict[str, Any] = {
        "name": rendered.meta_template_name,
        "language": {"code": rendered.language_code},
    }
    if components:
        template["components"] = components

    return {
        "messaging_product": "whatsapp",
        "to": rendered.to_e164,
        "type": "template",
        "template": template,
    }
