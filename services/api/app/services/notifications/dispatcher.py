from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.logging import error_fields
from app.services.dispatch.notify import (
    HANDOVER_REF_KEY,
    HandoverResolveTransientError,
    resolve_handover_secrets,
)
from app.services.identity import lookup_user_email
from app.services.notifications.adapters.base import (
    ChannelAdapter,
    FailureKind,
    OutboxMessage,
    SendResult,
)
from app.services.notifications.adapters.sms import sms_configured
from app.services.notifications.adapters.whatsapp import whatsapp_configured
from app.services.notifications.alert_email import (
    AlertFactsUnavailable,
    alert_email_allowed,
    record_announced_price,
    reopen_alert,
    with_alert_facts,
)
from app.services.notifications.alert_unsubscribe import is_alert_email
from app.services.notifications.dedupe import (
    DEFAULT_CHANNEL_ORDER,
    is_pending_dispatch,
    split_dedupe_key,
)
from app.services.notifications.duplicates import covered_by_order_confirmed
from app.services.notifications.fallback import (
    LEGACY_CHANNEL_ORDER,
    SMS_FALLBACK_ENABLED,
    DeliveryContext,
    channel_consented,
    channel_enabled,
    enqueue_fallback_row,
    log_fallback_decision,
    offers_email_consented,
    resolve_fallback_channel,
    resolve_primary_channel,
)
from app.services.notifications.inventory import recipient_user_id, write_in_app
from app.services.notifications.send_time_checks import SendCheckUnavailable, stale_reason
from app.services.notifications.staff_alert import alert_staff
from app.services.orders.delivered_email import (
    DELIVERED_REPORT_TEMPLATE,
    HELD_KEY,
    MESSAGE_PARKED_ACTION,
    PARKED_REASON,
    PARKING_MARK,
    RECIPIENT_UNREADABLE,
    delivered_email_queued,
    generic_delivered_order_id,
    hold_times,
    may_send_without_audit_log,
    message_parked,
    note_overdue,
    noted,
    nothing_to_wait_for,
    order_delivered_email_enabled,
    record_parked_message,
    record_parked_message_not_needed,
    record_unknown_delivery,
    waited_too_long,
)
from app.services.orders.new_order_details import fill_new_order
from app.services.pickup.notify import (
    PIN_PLACEHOLDER_DETAILS,
    PIN_REF_KEY,
    PinResolveTransientError,
    resolve_pickup_secrets,
)
from app.services.whatsapp_consent import stop_state

logger = logging.getLogger(__name__)

#: What the buyer reads when the pickup message goes out without its PIN. No code, and no
#: promise of one.
PLAIN_PICKUP_DETAILS = "Your order is ready to collect from the shop."
#: Added to the courier email when its handover code could not be read.
HANDOVER_CODE_HINT = "Your handover code is in your Convergeo order page."


def _code_free_copy(payload: dict[str, Any]) -> dict[str, Any]:
    """The email copy of a message whose pickup or handover code could not be read.

    The reference keys are dropped (the dispatcher would resolve them again for email and hit
    the same failing lookup) and the pickup sentence no longer points at a PIN.
    """
    copy = {k: v for k, v in payload.items() if k not in (PIN_REF_KEY, HANDOVER_REF_KEY)}
    if "pickup_details" in copy:
        copy["pickup_details"] = PLAIN_PICKUP_DETAILS
    if HANDOVER_REF_KEY in payload:
        # The courier message normally carries the handover code. Without it, say where it is.
        tracking = str(copy.get("tracking_info") or "").strip()
        copy["tracking_info"] = f"{tracking} {HANDOVER_CODE_HINT}".strip()
    return copy


OUTBOX_TABLE = "notification_outbox"
PROFILES_TABLE = "profiles"
DEFAULT_BATCH_SIZE = 50
# Replies to the user's own STOP/START message and login codes they just asked for do
# not need a stored marketing-style opt-in.
WHATSAPP_OPT_IN_EXEMPT_TEMPLATES = frozenset({"otp_login", "compliance_confirmation"})

#: ``feature_flags.whatsapp_opt_in_required`` (default OFF). While off, the dispatcher keeps
#: the previous WhatsApp behaviour (an unset preference counts as yes). Turn it on only
#: after the sign-up/checkout tick boxes ship and consent has been collected; otherwise
#: every existing profile (opt-in NULL) would silently drop to SMS.
WHATSAPP_OPT_IN_FLAG = "whatsapp_opt_in_required"
DEFAULT_MAX_ATTEMPTS = 5
#: How long a claimed outbox row stays hidden from other workers (crash recovery).
CLAIM_LEASE_SECONDS = 300
#: Payload marker written (under the claim) just before the provider call. A row that is
#: re-claimed with this marker still set may already have been accepted by the provider, so it
#: is never sent again: it is parked as ``failed`` with ``delivery_unknown`` for human review.
SEND_STARTED_KEY = "_send_started_at"
DELIVERY_UNKNOWN_KEY = "delivery_unknown"


def _clean_payload(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k != SEND_STARTED_KEY}


#: Why a row ended ``failed``, kept in its payload so support can read it.
FAILURE_REASON_KEY = "failure_reason"
_SAFE_REASON = re.compile(r"[A-Za-z0-9_]{1,80}")


def failure_reason(result: SendResult) -> str:
    """The adapter's fixed code, never ``result.message``: provider text can echo a
    token, a phone number or the message itself."""
    if result.reason and _SAFE_REASON.fullmatch(result.reason):
        return result.reason
    return "unspecified"


DEFAULT_BACKOFF_BASE_SECONDS = 60
DEFAULT_CHANNEL_PACE_SECONDS: dict[str, float] = {
    "whatsapp": 0.05,
    "sms": 0.05,
    "email": 0.05,
}

DEFAULT_RECIPIENT_TZ = "Africa/Lusaka"
QUIET_HOURS_START = 21
QUIET_HOURS_END = 7


class TemplateClass(StrEnum):
    TRANSACTIONAL = "transactional"
    MARKETING = "marketing"


TEMPLATE_CLASSIFICATION: dict[str, TemplateClass] = {
    # WhatsApp lifecycle (utility / transactional)
    "order_confirmed": TemplateClass.TRANSACTIONAL,
    "payment_received": TemplateClass.TRANSACTIONAL,
    "order_shipped": TemplateClass.TRANSACTIONAL,
    "order_ready_pickup": TemplateClass.TRANSACTIONAL,
    "order_delivered": TemplateClass.TRANSACTIONAL,
    "vendor_new_order": TemplateClass.TRANSACTIONAL,
    "otp_login": TemplateClass.TRANSACTIONAL,
    "event_cancelled": TemplateClass.TRANSACTIONAL,
    "event_schedule_changed": TemplateClass.TRANSACTIONAL,
    # Never-silent lifecycle events (E1/E4) — transactional, never deferred.
    "rfq_quoted": TemplateClass.TRANSACTIONAL,
    "import_quote_ready": TemplateClass.TRANSACTIONAL,
    "service_quote_accepted": TemplateClass.TRANSACTIONAL,
    "order_cancelled": TemplateClass.TRANSACTIONAL,
    "payment_failed": TemplateClass.TRANSACTIONAL,
    "order_completed": TemplateClass.TRANSACTIONAL,
    "ticket_issued": TemplateClass.TRANSACTIONAL,
    "dispute_opened": TemplateClass.TRANSACTIONAL,
    "dispute_resolved": TemplateClass.TRANSACTIONAL,
    "payout_sent": TemplateClass.TRANSACTIONAL,
    "payout_failed": TemplateClass.TRANSACTIONAL,
    "gift_recipient_notice": TemplateClass.TRANSACTIONAL,
    "gift_ready_pickup": TemplateClass.TRANSACTIONAL,
    # Birthday offers are marketing: quiet hours + channel opt-out apply.
    "birthday_greeting": TemplateClass.MARKETING,
    # Email receipts & KYC outcomes
    "payment_receipt": TemplateClass.TRANSACTIONAL,
    "order_receipt": TemplateClass.TRANSACTIONAL,
    "kyc_approved": TemplateClass.TRANSACTIONAL,
    "kyc_rejected": TemplateClass.TRANSACTIONAL,
    # n8n operational — founder/vendor alerts are transactional
    "payout_failure_alert": TemplateClass.TRANSACTIONAL,
    "low_stock_alert": TemplateClass.TRANSACTIONAL,
    # Courier dispatch v1 — operational, never deferred by quiet hours.
    "courier_dispatch_request": TemplateClass.TRANSACTIONAL,
    "dispatch_stale_alert": TemplateClass.TRANSACTIONAL,
    # Logistics phase 1 (order_cancelled is classified above)
    "vendor_order_unconfirmed_alert": TemplateClass.TRANSACTIONAL,
    "admin_cod_confirm_call": TemplateClass.TRANSACTIONAL,
    "admin_refund_owed": TemplateClass.TRANSACTIONAL,
    "admin_order_support_request": TemplateClass.TRANSACTIONAL,
    # Engagement / nudge — quiet hours apply
    "review_request": TemplateClass.MARKETING,
    "abandoned_cart_recovery": TemplateClass.MARKETING,
    "kyc_nudge": TemplateClass.MARKETING,
    # Retention alerts (opt-in subscriptions) — quiet hours + consent apply.
    "price_drop_alert": TemplateClass.MARKETING,
    "back_in_stock_alert": TemplateClass.MARKETING,
    "saved_search_alert": TemplateClass.MARKETING,
    # Engagement digests (quiet hours + consent apply; in-app always lands).
    "points_earned": TemplateClass.MARKETING,
    "vendor_weekly_digest": TemplateClass.MARKETING,
    "vendor_onboarding_nudge": TemplateClass.MARKETING,
    "stale_listing_alert": TemplateClass.MARKETING,
}


#: WhatsApp-first marketing digests that have an email template but no SMS body. While
#: WhatsApp credentials are not configured they go straight to email (no SMS leg, no
#: guaranteed-to-fail WhatsApp attempt). The in-app notification is enqueued separately.
EMAIL_WHEN_WHATSAPP_UNAVAILABLE: frozenset[str] = frozenset(
    {
        "vendor_weekly_digest",
        "review_request",
        "abandoned_cart_recovery",
        "kyc_nudge",
        "vendor_onboarding_nudge",
        "stale_listing_alert",
        "order_placed",
        DELIVERED_REPORT_TEMPLATE,
    }
)


#: Templates that only exist as email (no WhatsApp provider template registered). They go to
#: email even when WhatsApp is configured, so a WhatsApp-only recipient is not dropped by a
#: render failure.
#: Marketing topics that need an ACTIVE subscription: ``notif_prefs[<template>] is True``.
#: Missing, null, false or any other value (e.g. a revoked subscription) means no send.
TOPIC_OPT_OUT_TEMPLATES: frozenset[str] = frozenset({"review_request"})

EMAIL_ONLY_TEMPLATES: frozenset[str] = frozenset(
    {
        "vendor_onboarding_nudge",
        "stale_listing_alert",
        "order_placed",
        DELIVERED_REPORT_TEMPLATE,
    }
)


#: Customer promotional emails: sent by email only when the customer switched "Send me
#: offers" on (``notif_prefs["marketing_email"] is True``). The general email preference,
#: which defaults to on, is not agreement to offers. Price drops are in this set (King,
#: 27 Dec 2026). Back in stock and saved search alerts, which the customer asked for one by
#: one, review requests (own topic setting) and vendor emails are not.
OFFERS_EMAIL_TEMPLATES: frozenset[str] = frozenset(
    {"birthday_greeting", "abandoned_cart_recovery", "points_earned", "price_drop_alert"}
)


def marketing_consent_ok(
    channel: str,
    recipient: dict[str, Any],
    notif_prefs: dict[str, Any],
    template: str | None = None,
) -> bool:
    """True only with an explicit channel preference (and, for WhatsApp, an opt-in timestamp)."""
    if channel == "sms":
        # Marketing is never sent by SMS, whatever the stored preference says.
        return False
    if channel == "email" and is_alert_email(template):
        # Price drops also need "Send me offers". Back in stock was asked for item by item:
        # that subscription is its consent.
        if template in OFFERS_EMAIL_TEMPLATES and not offers_email_consented(notif_prefs):
            return False
        return alert_email_allowed(notif_prefs)
    if not channel_consented(channel, notif_prefs):
        return False
    if (
        channel == "email"
        and template in OFFERS_EMAIL_TEMPLATES
        and not offers_email_consented(notif_prefs)
    ):
        return False
    if channel == "whatsapp" and not recipient.get("whatsapp_opt_in_at"):
        return False
    return True


def needs_email_floor(template: str | None) -> bool:
    """True for a message that is not a choice (an order update): it has email as its last way.

    Marketing never is, and neither is an answer the person only expects on WhatsApp.
    """
    return not is_marketing_template(template) and template not in WHATSAPP_OPT_IN_EXEMPT_TEMPLATES


def get_template_class(template: str | None) -> TemplateClass:
    if not template:
        return TemplateClass.TRANSACTIONAL
    return TEMPLATE_CLASSIFICATION.get(template, TemplateClass.TRANSACTIONAL)


def is_marketing_template(template: str | None) -> bool:
    return get_template_class(template) is TemplateClass.MARKETING


def is_quiet_hours(local_time: datetime) -> bool:
    """Return True when local time is inside marketing quiet hours (21:00–07:00)."""
    hour = local_time.hour
    return hour >= QUIET_HOURS_START or hour < QUIET_HOURS_END


def should_send_now(
    template_class: TemplateClass,
    now: datetime,
    tz: str = DEFAULT_RECIPIENT_TZ,
) -> bool:
    """Marketing messages defer during quiet hours; transactional always sends."""
    if template_class is TemplateClass.TRANSACTIONAL:
        return True
    local = now.astimezone(ZoneInfo(tz))
    return not is_quiet_hours(local)


def next_marketing_send_at(now: datetime, tz: str = DEFAULT_RECIPIENT_TZ) -> datetime:
    """Next UTC instant when marketing sends are allowed (07:00 local)."""
    local = now.astimezone(ZoneInfo(tz))
    if not is_quiet_hours(local):
        return now

    target_date = local.date()
    if local.hour >= QUIET_HOURS_START:
        target_date += timedelta(days=1)

    target_local = datetime.combine(
        target_date,
        time(QUIET_HOURS_END, 0),
        tzinfo=local.tzinfo,
    )
    return target_local.astimezone(UTC)


def resolve_recipient_timezone(
    notif_prefs: dict[str, Any] | None,
    payload: dict[str, Any] | None,
) -> str:
    prefs = notif_prefs or {}
    data = payload or {}
    for candidate in (prefs.get("timezone"), data.get("timezone")):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return DEFAULT_RECIPIENT_TZ


def live_channels_from_env() -> frozenset[str]:
    """Channels that can actually deliver right now. Email is always the floor."""
    live = {"email"}
    if whatsapp_configured():
        live.add("whatsapp")
    if SMS_FALLBACK_ENABLED and sms_configured():
        live.add("sms")
    return frozenset(live)


def route_to_live_channel(channel: str, live: frozenset[str] | None) -> str:
    """Skip channels that are not live (WhatsApp/SMS off) so the row goes out by email.

    ``live=None`` means "trust the requested channel" (tests and fully configured
    environments). Without this, a WhatsApp row would fail first and only reach email
    after a failed SMS leg, and an unconfigured SMS leg must never count as a send.
    """
    if live is None or channel in live:
        return channel
    # Only move FORWARD from the requested channel (whatsapp -> sms -> email). Going back
    # would resend on a channel that already failed and strand the email fallback.
    # Legacy order so a row queued as "sms" before SMS was parked moves on to email, never back
    # to WhatsApp.
    order = LEGACY_CHANNEL_ORDER
    start = order.index(channel) + 1 if channel in order else 0
    for candidate in order[start:]:
        if candidate in live:
            return candidate
    return "email"


class SupabaseService(Protocol):
    @property
    def client(self) -> Any:
        """Underlying Supabase client with table query builders."""
        ...


@dataclass(frozen=True, slots=True)
class DispatchStats:
    processed: int = 0
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    retried: int = 0


def compute_backoff_seconds(
    attempts: int,
    *,
    base_seconds: int = DEFAULT_BACKOFF_BASE_SECONDS,
) -> int:
    """Exponential backoff from the attempt count (1-indexed after increment)."""
    exponent = max(attempts - 1, 0)
    return int(base_seconds * (2**exponent))


def _parse_timestamp(value: str | None) -> datetime | None:
    if value is None:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def has_any_channel_enabled(notif_prefs: dict[str, Any] | None) -> bool:
    """Return True when at least one delivery channel is enabled in prefs."""
    prefs = notif_prefs or {}
    return any(channel_enabled(channel, prefs) for channel in DEFAULT_CHANNEL_ORDER)


def resolve_channel(
    requested_channel: str,
    notif_prefs: dict[str, Any] | None,
) -> str:
    """Honor recipient prefs; fall back through whatsapp → email when absent.

    With every channel off the answer is email, never the channel the
    person switched off. Marketing is then suppressed, because email is off as well.
    """
    prefs = notif_prefs or {}
    order = DEFAULT_CHANNEL_ORDER

    if requested_channel in order and channel_enabled(requested_channel, prefs):
        return requested_channel
    if requested_channel == "sms" and channel_enabled("email", prefs):
        # A row queued as SMS before SMS was parked goes out by email, not WhatsApp again.
        return "email"

    for channel in order:
        if channel_enabled(channel, prefs):
            return channel

    return "email"


class NotificationDispatcher:
    def __init__(
        self,
        supabase: SupabaseService,
        adapters: dict[str, ChannelAdapter],
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff_base_seconds: int = DEFAULT_BACKOFF_BASE_SECONDS,
        channel_pace_seconds: dict[str, float] | None = None,
        live_channels: frozenset[str] | None = None,
    ) -> None:
        self._live_channels = live_channels
        self._supabase = supabase
        self._adapters = adapters
        self._batch_size = batch_size
        self._max_attempts = max_attempts
        self._claim_tokens: dict[str, str] = {}
        self._backoff_base_seconds = backoff_base_seconds
        self._channel_pace_seconds = channel_pace_seconds or DEFAULT_CHANNEL_PACE_SECONDS
        self._last_send_at: dict[str, datetime] = {}

    @property
    def client(self) -> Any:
        return self._supabase.client

    def fetch_pending_rows(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Poll pending rows ready for dispatch (uses status + next_retry_at index)."""
        current = now or datetime.now(UTC)
        now_iso = current.isoformat()
        response = (
            self.client.table(OUTBOX_TABLE)
            .select("*")
            .eq("status", "pending")
            .or_(f"next_retry_at.is.null,next_retry_at.lte.{now_iso}")
            .order("created_at")
            .limit(self._batch_size)
            .execute()
        )
        data = response.data
        if not isinstance(data, list):
            return []
        return [row for row in data if isinstance(row, dict)]

    def fetch_notif_prefs(self, recipient_id: str) -> dict[str, Any]:
        try:
            response = (
                self.client.table(PROFILES_TABLE)
                .select("notif_prefs")
                .eq("id", recipient_id)
                .maybe_single()
                .execute()
            )
            row = response.data
            if isinstance(row, dict):
                prefs = row.get("notif_prefs")
                if isinstance(prefs, dict):
                    return prefs
        except Exception:
            logger.debug("Failed to load notif_prefs for recipient", extra=error_fields())
        return {}

    def whatsapp_opt_in_required(self) -> bool:
        """``feature_flags.whatsapp_opt_in_required``; False when the row is missing.

        When it cannot be read the answer is True: a person without a recorded opt-in then
        gets this message by SMS or email instead of a WhatsApp message they never agreed to.
        """
        try:
            response = (
                self.client.table("feature_flags")
                .select("enabled")
                .eq("flag", WHATSAPP_OPT_IN_FLAG)
                .limit(1)
                .execute()
            )
            rows = response.data
            return bool(
                isinstance(rows, list)
                and rows
                and isinstance(rows[0], dict)
                and rows[0].get("enabled") is True
            )
        except Exception:
            logger.debug("Failed to read whatsapp_opt_in_required flag", extra=error_fields())
            return True

    def fetch_recipient(self, recipient_id: str) -> dict[str, Any]:
        """Load the recipient's contact + prefs (phone, locale, notif_prefs)."""
        try:
            response = (
                self.client.table(PROFILES_TABLE)
                .select("phone, locale, notif_prefs, whatsapp_opt_in_at")
                .eq("id", recipient_id)
                .maybe_single()
                .execute()
            )
            row = response.data
            if isinstance(row, dict):
                return row
        except Exception:
            logger.debug("Failed to load recipient profile", extra=error_fields())
        return {}

    def fetch_row(self, row_id: str) -> dict[str, Any] | None:
        response = (
            self.client.table(OUTBOX_TABLE).select("*").eq("id", row_id).maybe_single().execute()
        )
        row = response.data
        return row if isinstance(row, dict) else None

    def _owned_update(self, row_id: str, body: dict[str, Any]) -> bool:
        """Update a pending row only while this worker still owns the claim.

        The claim's ``updated_at`` is the owner token: the ``set_updated_at`` trigger rotates it
        on every write, so a worker whose lease expired and whose row was re-claimed by another
        worker matches no row and cannot complete (or retry, or fail) it. Each successful write
        hands back the next token. Without a held token (direct calls outside a claim) it falls
        back to a plain pending-row update.
        """
        query = (
            self.client.table(OUTBOX_TABLE).update(body).eq("id", row_id).eq("status", "pending")
        )
        token = self._claim_tokens.get(row_id)
        if token is not None:
            query = query.eq("updated_at", token)
        data = query.execute().data
        rows = data if isinstance(data, list) else ([data] if data else [])
        if not rows:
            return False
        new_token = rows[0].get("updated_at") if isinstance(rows[0], dict) else None
        if token is not None and isinstance(new_token, str) and new_token:
            self._claim_tokens[row_id] = new_token
        return True

    def mark_sent(
        self,
        row_id: str,
        *,
        payload: dict[str, Any] | None = None,
        provider_message_id: str | None = None,
    ) -> bool:
        update_body: dict[str, Any] = {"status": "sent"}
        if payload is not None:
            # The enqueue-time payload (never the send payload, which can carry a derived
            # pickup PIN), without the send-started marker. The provider id is stored so
            # Meta delivery webhooks (failed/undelivered) can find this row and trigger the
            # SMS fallback.
            clean = _clean_payload(payload)
            if provider_message_id:
                clean = {**clean, "whatsapp_message_id": provider_message_id}
            update_body["payload"] = clean
        return self._owned_update(row_id, update_body)

    def claim_row(self, fresh: dict[str, Any]) -> bool:
        """Atomically claim a pending row before sending (compare-and-swap on ``updated_at``).

        ``UPDATE ... WHERE id = ? AND status = 'pending' AND updated_at = <value we read>``:
        the ``set_updated_at`` trigger changes ``updated_at`` on every update, so when two
        workers read the same row only one UPDATE matches and the other gets no row back and
        must not send. The claim also pushes ``next_retry_at`` out by a lease, so a worker that
        crashes after claiming leaves the row to be retried after the lease, not at once. The
        new ``updated_at`` becomes this worker's owner token for every later write.
        Fails closed: a claim error counts as not claimed.
        """
        row_id = str(fresh.get("id", ""))
        version = fresh.get("updated_at")
        if not row_id or not isinstance(version, str) or not version:
            return False
        # From the real claim time, not the batch start: a long batch must not hand later
        # rows an already-expired lease.
        lease_until = datetime.now(UTC) + timedelta(seconds=CLAIM_LEASE_SECONDS)
        try:
            response = (
                self.client.table(OUTBOX_TABLE)
                .update({"next_retry_at": lease_until.isoformat()})
                .eq("id", row_id)
                .eq("status", "pending")
                .eq("updated_at", version)
                .execute()
            )
        except Exception:
            logger.warning("Outbox claim failed; skipping row", extra=error_fields())
            return False
        data = response.data
        if not (isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict)):
            return False
        token = data[0].get("updated_at")
        if not isinstance(token, str) or not token:
            return False
        self._claim_tokens[row_id] = token
        return True

    def mark_send_started(self, row_id: str, *, payload: dict[str, Any], now: datetime) -> bool:
        """Record, under the claim, that the provider call is about to happen."""
        return self._owned_update(
            row_id, {"payload": {**_clean_payload(payload), SEND_STARTED_KEY: now.isoformat()}}
        )

    def mark_delivery_unknown(self, row_id: str, *, payload: dict[str, Any]) -> bool:
        """Park a row whose earlier send may have been accepted. Never resent, never falls back."""
        return self._owned_update(
            row_id,
            {
                "status": "failed",
                "next_retry_at": None,
                "payload": {**_clean_payload(payload), DELIVERY_UNKNOWN_KEY: True},
            },
        )

    def _wait_for_audit_log(
        self,
        row_id: str,
        fresh: dict[str, Any],
        order_id: str,
        payload: dict[str, Any],
        payload_dict: dict[str, Any],
        *,
        now: datetime,
    ) -> str | None:
        """An ordinary "delivered" message whose audit log cannot be read.

        Held on the outbox row's own clock. At the limit staff are alerted through the error
        log, and the message is sent (``None``) only if the outbox alone shows that the email
        did not go and nothing of the order is parked. Otherwise it is parked, never sent.
        """
        held = hold_times(payload, now)
        waiting = {**payload, HELD_KEY: held}
        if not waited_too_long(held):
            self._owned_update(row_id, {"payload": _clean_payload(waiting)})
            return "skipped"
        send = PARKING_MARK not in held and may_send_without_audit_log(self.client, order_id)
        alert_staff(
            logger,
            "audit log unreadable past the limit: %s delivered message, order %s",
            "sending" if send else "parking",
            order_id=order_id,
            today=now.date(),
        )
        if not send:
            held[PARKING_MARK] = "1"
            return self._park_delivered_message(row_id, fresh, waiting)
        payload.pop(HELD_KEY, None)
        payload_dict.pop(HELD_KEY, None)
        return None

    def _park_delivered_message(
        self, row_id: str, fresh: dict[str, Any], payload: dict[str, Any]
    ) -> str:
        if not self.mark_failed(
            row_id,
            attempts=int(fresh.get("attempts", 0)),
            payload={**payload, FAILURE_REASON_KEY: PARKED_REASON},
        ):
            return "skipped"
        return "failed"

    def _park_unknown(self, row_id: str, *, template: Any, payload: dict[str, Any]) -> bool:
        """``mark_delivery_unknown``, after a staff-visible note for the delivered email.

        The note comes first: if it cannot be written the row stays pending with its
        send-started marker, so it is never resent and is parked on a later look.
        """
        order_id = payload.get("order_id")
        if (
            template == DELIVERED_REPORT_TEMPLATE
            and order_id
            and not record_unknown_delivery(self.client, str(order_id), row_id)
        ):
            return False
        return self.mark_delivery_unknown(row_id, payload=payload)

    def mark_failed(
        self, row_id: str, *, attempts: int, payload: dict[str, Any] | None = None
    ) -> bool:
        body: dict[str, Any] = {"status": "failed", "attempts": attempts, "next_retry_at": None}
        if payload is not None:
            body["payload"] = _clean_payload(payload)
        return self._owned_update(row_id, body)

    def mark_suppressed(
        self,
        row_id: str,
        *,
        reason: str,
        payload: dict[str, Any],
    ) -> bool:
        """Terminal no-send for marketing rows blocked by recipient consent."""
        merged = {**_clean_payload(payload), "_suppressed": True, "suppression_reason": reason}
        return self._owned_update(
            row_id, {"status": "sent", "payload": merged, "next_retry_at": None}
        )

    def schedule_retry(
        self,
        row_id: str,
        *,
        attempts: int,
        next_retry_at: datetime,
        payload: dict[str, Any] | None = None,
    ) -> bool:
        body: dict[str, Any] = {
            "status": "pending",
            "attempts": attempts,
            "next_retry_at": next_retry_at.isoformat(),
        }
        if payload is not None:
            body["payload"] = _clean_payload(payload)
        return self._owned_update(row_id, body)

    def _enqueue_channel_fallback(
        self,
        *,
        dedupe_key: str,
        channel: str,
        failure_kind: FailureKind,
        notif_prefs: dict[str, Any],
        template: str | None,
        payload: dict[str, Any],
        attempts: int,
    ) -> bool:
        """After a terminal channel failure, queue the next fallback channel (if any).

        Returns False only when the fallback row could not be queued (a database error), so a
        caller that must not lose the message can retry instead of closing the row.

        whatsapp -> sms -> email per resolve_fallback_channel + recipient prefs. The
        fallback row reuses the same template + payload (recipient contact already
        injected) on a distinct dedupe_key, so it never collides with the failed row.
        A fallback-enqueue error must not break the dispatch loop.
        """
        event_type, entity_id = split_dedupe_key(dedupe_key)
        if not event_type or not entity_id:
            return True
        if payload.get("whatsapp_only"):
            return True
        decision = resolve_fallback_channel(
            DeliveryContext(channel=channel, send_failed=True, failure_kind=failure_kind),
            notif_prefs,
            email_floor=needs_email_floor(template),
        )
        if decision.next_channel is None or decision.next_channel == channel:
            return True
        try:
            enqueue_fallback_row(
                self.client,
                event_type=event_type,
                entity_id=entity_id,
                decision=decision,
                template=template,
                payload=payload,
                attempts=attempts,
            )
        except Exception:
            logger.warning("Failed to enqueue notification fallback row", extra=error_fields())
            return False
        return True

    async def run_batch(self, *, now: datetime | None = None) -> DispatchStats:
        current = now or datetime.now(UTC)
        stats = DispatchStats()
        rows = self.fetch_pending_rows(now=current)

        for row in rows:
            outcome = await self._process_row(row, now=current)
            stats = DispatchStats(
                processed=stats.processed + 1,
                sent=stats.sent + (1 if outcome == "sent" else 0),
                failed=stats.failed + (1 if outcome == "failed" else 0),
                skipped=stats.skipped + (1 if outcome == "skipped" else 0),
                retried=stats.retried + (1 if outcome == "retried" else 0),
            )

        return stats

    async def _process_row(self, row: dict[str, Any], *, now: datetime) -> str:
        row_id = str(row.get("id", ""))
        try:
            return await self._process_claimed_row(row, now=now)
        finally:
            self._claim_tokens.pop(row_id, None)

    async def _process_claimed_row(self, row: dict[str, Any], *, now: datetime) -> str:
        row_id = str(row.get("id", ""))
        if not row_id:
            return "skipped"

        fresh = self.fetch_row(row_id)
        if fresh is None or not is_pending_dispatch(fresh):
            return "skipped"

        next_retry_at = _parse_timestamp(fresh.get("next_retry_at"))
        if next_retry_at is not None and next_retry_at > now:
            return "skipped"

        # Claim before any side effect (in-app row, send): two workers must never both send.
        if not self.claim_row(fresh):
            return "skipped"

        payload = fresh.get("payload")
        raw_payload = dict(payload) if isinstance(payload, dict) else {}
        if raw_payload.get(SEND_STARTED_KEY):
            # An earlier worker got as far as the provider call and never recorded the result.
            # The provider may have accepted it, so do not send again and do not fall back to
            # another channel (that could double-notify): park it for review.
            logger.error(
                "Outbox row has an unrecorded send attempt; parking without resend",
                extra={"event": "outbox_delivery_unknown", "row_id": row_id},
            )
            if self._park_unknown(row_id, template=fresh.get("template"), payload=raw_payload):
                return "failed"
            return "skipped"
        payload_dict = raw_payload
        # The enqueue-time payload, kept untouched: later code injects phone/email/locale
        # into `payload_dict`, and none of that may be written back on a successful send.
        original_payload = dict(payload_dict)
        # Vendor-addressed templates (KYC, listing flags, clips, tickets) name the
        # vendor owner as `owner_user_id` and carry no `recipient_id`; without this
        # fallback they got no phone or email and every channel failed permanently.
        template_for_recipient = fresh.get("template")
        recipient_id = recipient_user_id(
            self.client,
            template_for_recipient if isinstance(template_for_recipient, str) else None,
            payload_dict,
        )
        recipient = self.fetch_recipient(str(recipient_id)) if recipient_id is not None else {}
        notif_prefs_raw = recipient.get("notif_prefs")
        notif_prefs = notif_prefs_raw if isinstance(notif_prefs_raw, dict) else {}

        # Inject the recipient's destination contact so the adapters/templates can
        # address them: WhatsApp render needs `to` (E.164), SMS needs `phone`,
        # WhatsApp locale selection reads `locale`. Enqueue-time payload wins if set.
        phone = recipient.get("phone")
        if isinstance(phone, str) and phone:
            payload_dict.setdefault("to", phone)
            payload_dict.setdefault("phone", phone)
        locale = recipient.get("locale")
        if isinstance(locale, str) and locale:
            payload_dict.setdefault("locale", locale)

        template_name = fresh.get("template") if isinstance(fresh.get("template"), str) else None
        fill_new_order(self.client, template_name, payload_dict)
        template_class = get_template_class(template_name)
        recipient_tz = resolve_recipient_timezone(notif_prefs, payload_dict)
        if not should_send_now(template_class, now, recipient_tz):
            next_at = next_marketing_send_at(now, recipient_tz)
            self.schedule_retry(
                row_id,
                attempts=int(fresh.get("attempts", 0)),
                next_retry_at=next_at,
            )
            return "skipped"

        # In-app first and independent of the delivery channel: it must land even when
        # every external channel is off or the email send later fails.
        if recipient_id is not None:
            write_in_app(
                self.client,
                template=template_name,
                dedupe_key=str(fresh.get("dedupe_key", "")),
                payload={**original_payload, "recipient_id": str(recipient_id)},
            )

        if covered_by_order_confirmed(self.client, template_name, original_payload):
            self.mark_suppressed(
                row_id, reason="covered_by_order_confirmed", payload=original_payload
            )
            return "skipped"

        requested_channel = str(fresh.get("channel", "whatsapp"))
        alert_email = is_alert_email(template_name)
        answers_the_person = template_name in WHATSAPP_OPT_IN_EXEMPT_TEMPLATES
        channel = (
            # A sign-in code or the answer to STOP goes where the person is waiting for it, and
            # an order email never turns into the WhatsApp message that has just failed.
            # A message that only exists as email still follows the person's email setting below.
            # Price-drop / back-in-stock alerts exist only as email.
            "email"
            if alert_email
            else requested_channel
            if (requested_channel == "whatsapp" and answers_the_person)
            or (
                requested_channel == "email"
                and template_name not in EMAIL_ONLY_TEMPLATES
                and not is_marketing_template(template_name)
            )
            else resolve_channel(requested_channel, notif_prefs)
        )
        if (
            channel == "whatsapp"
            and recipient_id is not None
            and recipient
            and not recipient.get("whatsapp_opt_in_at")
            and template_name not in WHATSAPP_OPT_IN_EXEMPT_TEMPLATES
            and self.whatsapp_opt_in_required()
        ):
            # No recorded WhatsApp opt-in (Meta policy): use SMS or email instead.
            if template_name in EMAIL_WHEN_WHATSAPP_UNAVAILABLE:
                # Vendor digests/nudges are designed to fall back to email, never SMS.
                if not channel_enabled("email", notif_prefs):
                    self.mark_suppressed(
                        row_id,
                        reason=(
                            "marketing_opt_out"
                            if is_marketing_template(template_name)
                            else "whatsapp_no_opt_in_email_opt_out"
                        ),
                        payload=original_payload,
                    )
                    return "skipped"
                channel = "email"
            else:
                decision = resolve_primary_channel(notif_prefs, whatsapp_opt_in=False)
                channel = decision.next_channel or "email"
                log_fallback_decision(
                    decision,
                    outbox_id=row_id,
                    event_type=split_dedupe_key(str(fresh.get("dedupe_key", "")))[0],
                )
        if template_name == DELIVERED_REPORT_TEMPLATE and not order_delivered_email_enabled():
            self.mark_suppressed(
                row_id, reason="delivered_email_switched_off", payload=original_payload
            )
            return "skipped"
        if template_name == DELIVERED_REPORT_TEMPLATE and not recipient:
            # The buyer's email choice cannot be checked, so nothing is sent. Tried again
            # until the maximum wait, then given up; the ordinary message stays held.
            report_hold = hold_times(original_payload, now)
            waiting = {**original_payload, HELD_KEY: report_hold}
            attempts = int(fresh.get("attempts", 0))
            if not waited_too_long(report_hold):
                self.schedule_retry(
                    row_id,
                    attempts=attempts,
                    next_retry_at=now + timedelta(seconds=CLAIM_LEASE_SECONDS),
                    payload=waiting,
                )
                return "retried"
            self.mark_failed(
                row_id,
                attempts=attempts,
                payload={**waiting, FAILURE_REASON_KEY: RECIPIENT_UNREADABLE},
            )
            return "failed"
        if template_name == DELIVERED_REPORT_TEMPLATE and not channel_enabled("email", notif_prefs):
            # Decided before the live-channel routing below, which would turn a WhatsApp
            # choice back into email. The ordinary "delivered" message still goes.
            self.mark_suppressed(row_id, reason="channel_opt_out", payload=original_payload)
            return "skipped"
        if not is_marketing_template(template_name):
            # Transactional messages ignore a "email off" preference when nothing else is
            # live; the bell row above always lands.
            channel = route_to_live_channel(channel, self._live_channels)
        if is_marketing_template(template_name) and not channel_enabled(channel, notif_prefs):
            self.mark_suppressed(
                row_id,
                reason="marketing_opt_out",
                payload=original_payload,
            )
            return "skipped"

        if (
            channel == "whatsapp"
            and template_name in EMAIL_WHEN_WHATSAPP_UNAVAILABLE
            and (
                template_name in EMAIL_ONLY_TEMPLATES
                or not whatsapp_configured()
                # Rows that carry an explicit blank phone (n8n nudges for phoneless vendors)
                # can never go out on WhatsApp; rows without the key resolve it from the profile.
                or (
                    "phone_e164" in payload_dict
                    and not str(payload_dict["phone_e164"] or "").strip()
                )
            )
        ):
            if not channel_enabled("email", notif_prefs):
                self.mark_suppressed(
                    row_id,
                    reason="whatsapp_unavailable_email_opt_out",
                    payload=original_payload,
                )
                return "skipped"
            channel = "email"

        if (
            template_name in TOPIC_OPT_OUT_TEMPLATES
            and recipient
            and notif_prefs.get(template_name) is not True
        ):
            # Topic-level subscription (e.g. review requests) must be active, checked at
            # dispatch time so a revoke after enqueue still wins. With no profile loaded the
            # marketing block below retries and then suppresses.
            self.mark_suppressed(row_id, reason="topic_not_subscribed", payload=original_payload)
            return "skipped"

        if is_marketing_template(template_name):
            # Marketing fails closed on the FINAL channel: no profile (or a failed lookup),
            # a missing/null preference, or (WhatsApp) no recorded opt-in timestamp = no send.
            if not recipient:
                attempts = int(fresh.get("attempts", 0)) + 1
                if attempts >= self._max_attempts:
                    if self.mark_suppressed(
                        row_id, reason="marketing_consent_unknown", payload=original_payload
                    ):
                        self._reopen_alert(row_id, template_name, original_payload)
                    return "skipped"
                self.schedule_retry(
                    row_id,
                    attempts=attempts,
                    next_retry_at=now
                    + timedelta(
                        seconds=compute_backoff_seconds(
                            attempts, base_seconds=self._backoff_base_seconds
                        )
                    ),
                )
                return "retried"
            if not marketing_consent_ok(channel, recipient, notif_prefs, template_name):
                # Try a channel the person explicitly consented to before giving up (e.g.
                # email yes, WhatsApp opt-in timestamp missing). Never a channel without consent.
                # Marketing never falls back to SMS (paid, no per-message consent trail).
                alternatives = ("email",)
                consented = next(
                    (
                        alt
                        for alt in alternatives
                        if alt != channel
                        and marketing_consent_ok(alt, recipient, notif_prefs, template_name)
                    ),
                    None,
                )
                if consented is None:
                    self.mark_suppressed(
                        row_id,
                        reason="marketing_opt_out",
                        payload=original_payload,
                    )
                    return "skipped"
                channel = consented

        covered = generic_delivered_order_id(
            str(fresh.get("dedupe_key", "")), template_name, original_payload
        )
        # One message of this order parked means no other goes by itself, on any channel.
        # The email rows are looked up below, where the report's answer is read.
        sibling_parked = False
        # Set once an unreadable audit log has been waited for long enough to send anyway.
        gave_up = False
        if covered and channel != "email":
            found = message_parked(self.client, covered)
            if found is None:
                outcome = self._wait_for_audit_log(
                    row_id, fresh, covered, original_payload, payload_dict, now=now
                )
                if outcome is not None:
                    return outcome
                gave_up = True
            sibling_parked = bool(found)
        run_out = sibling_parked
        if covered and HELD_KEY in original_payload:
            # A "parked" entry counts as run out whatever the stored wait says.
            entry = noted(self.client, covered, MESSAGE_PARKED_ACTION, row_id)
            if entry is None:
                if not nothing_to_wait_for(self.client, covered):
                    outcome = self._wait_for_audit_log(
                        row_id, fresh, covered, original_payload, payload_dict, now=now
                    )
                    if outcome is not None:
                        return outcome
                    gave_up = True
                # Drop the wait: it could never be parked either, with the log unreadable.
                original_payload.pop(HELD_KEY, None)
                payload_dict.pop(HELD_KEY, None)
                entry = False
            run_out = (
                run_out
                or entry
                or (
                    HELD_KEY in original_payload
                    and waited_too_long(hold_times(original_payload, now))
                )
            )
        if not gave_up and (channel == "email" or run_out):
            # A generic "delivered" row that ends up as an email (WhatsApp off, or not
            # chosen, or a fallback row) would be a second email next to the one with the deadline.
            queued = delivered_email_queued(self.client, covered) if covered else False
            # One message of this order parked means the others are not sent either.
            parked = message_parked(self.client, covered) if covered and queued is False else False
            if parked is None:
                # Unreadable: hold, on or off, up to the same limit.
                outcome = self._wait_for_audit_log(
                    row_id, fresh, covered, original_payload, payload_dict, now=now
                )
                if outcome is not None:
                    return outcome
                run_out = False
            held = hold_times(original_payload, now) if covered and queued is not True else None
            # ``None``: the email is still on its way, or cannot be read, so this row stays
            # pending and is tried again when the claim lease ends. Not for ever: past the
            # maximum wait it is parked for staff and never sent, whatever the email does then.
            if held is not None and (
                queued is None
                or parked
                or run_out
                or (HELD_KEY in original_payload and waited_too_long(held))
            ):
                waiting = {**original_payload, HELD_KEY: held}
                if parked or run_out or waited_too_long(held):
                    held[PARKING_MARK] = "1"
                # Saved first: if the note or the parking fails, the next look still knows.
                try:
                    saved = self._owned_update(row_id, {"payload": _clean_payload(waiting)})
                except Exception:
                    # A run-out wait that could not be saved would start again after an
                    # outage. The staff note outlives that, and holds the message by itself.
                    if waited_too_long(held):
                        record_parked_message(self.client, covered, row_id)
                    raise
                if not saved:
                    return "skipped"
                if not (parked or run_out or waited_too_long(held)):
                    return "skipped"
                # The note next, so staff can see the row. Not for ever: if it still cannot be
                # written well past the limit, the row is parked and the error log is the alert.
                if not record_parked_message(self.client, covered, row_id):
                    if not note_overdue(held):
                        return "skipped"
                    alert_staff(
                        logger,
                        "delivered message parked for staff without an audit log entry, order %s",
                        order_id=covered,
                        today=now.date(),
                    )
                return self._park_delivered_message(row_id, fresh, waiting)
            # An entry may already say "parked": say that the email went after all.
            if (
                queued
                and HELD_KEY in original_payload
                and not record_parked_message_not_needed(self.client, covered, row_id)
            ):
                correcting = hold_times(original_payload, now)
                if not note_overdue(correcting):
                    waiting = {**original_payload, HELD_KEY: correcting}
                    self._owned_update(row_id, {"payload": _clean_payload(waiting)})
                    return "skipped"
                # Close it anyway: the email went, so nothing is owed to the buyer.
                alert_staff(
                    logger,
                    "delivered message closed with its staff entry uncorrected, order %s",
                    order_id=covered,
                    today=now.date(),
                )
            # It has an answer: an earlier wait must not count towards a later one.
            original_payload.pop(HELD_KEY, None)
            payload_dict.pop(HELD_KEY, None)
            if queued:
                self.mark_suppressed(
                    row_id, reason="delivered_email_already_queued", payload=original_payload
                )
                return "skipped"

        if channel != "whatsapp" and original_payload.get("whatsapp_only"):
            self.mark_suppressed(row_id, reason="email_already_queued", payload=original_payload)
            return "skipped"

        adapter = self._adapters.get(channel)
        if adapter is None:
            logger.error("No adapter registered for channel", extra={"channel": channel})
            self.mark_failed(
                row_id,
                attempts=int(fresh.get("attempts", 0)) + 1,
                payload={**original_payload, FAILURE_REASON_KEY: "no_channel_adapter"},
            )
            return "failed"

        # Email is the tertiary channel and its recipient lives only in auth.users
        # (profiles has no email column). Resolve it via the admin API only once the
        # effective channel is email and the payload doesn't already carry an address
        # — the whatsapp/sms legs never pay for this lookup. Keyed off the *resolved*
        # channel so a whatsapp/sms row that prefs redirect to email is addressed too.
        if channel == "email" and recipient_id is not None and not payload_dict.get("email"):
            resolved_email = lookup_user_email(self._supabase, user_id=str(recipient_id))
            if resolved_email:
                payload_dict["email"] = resolved_email

        await self._apply_channel_pace(channel, now=now)

        # Pickup PINs are never stored in the outbox: the row carries a reference and
        # the PIN is derived here, in memory only. `payload_dict` (reference form) is
        # what every persisting path below (fallback rows, suppression) keeps using.
        try:
            if alert_email and template_name is not None:
                # Live price, stock and subscription; the unsubscribe token is never stored.
                send_payload = with_alert_facts(
                    self.client, template_name, payload_dict, str(recipient_id)
                )
            else:
                send_payload = resolve_pickup_secrets(self.client, payload_dict)
                if send_payload is not None:
                    send_payload = resolve_handover_secrets(send_payload)
        except (PinResolveTransientError, HandoverResolveTransientError, AlertFactsUnavailable):
            # Temporary DB/network error: keep the row pending and retry with backoff
            # (terminal `failed` once attempts are exhausted), never silently drop it.
            if alert_email:
                return self._retry_unavailable(row_id, fresh, original_payload, now=now)
            # An order message whose pickup code or handover code could not be read: after the
            # last try the buyer still gets the plain email (no code) if the message is true.
            last_try = int(fresh.get("attempts", 0)) + 1 >= self._max_attempts
            if channel == "email" and last_try and template_name != "gift_ready_pickup":
                # The email itself: send it without the code, after the same checks below.
                send_payload = _code_free_copy(payload_dict)
            else:
                return self._retry_order_lookup(
                    row_id,
                    fresh,
                    original_payload,
                    lookup="secret",
                    now=now,
                    channel=channel,
                    notif_prefs=notif_prefs,
                    template_name=template_name,
                    payload_dict=payload_dict,
                )
        if send_payload is None:
            # Token re-issued, order no longer ready, or unresolvable: sending a stale
            # or missing PIN would mislead the customer. Close the row without sending.
            # Same for an alert that was turned off or is no longer true.
            reason = "alert_no_longer_valid" if alert_email else "pickup_pin_unavailable"
            self.mark_suppressed(row_id, reason=reason, payload=original_payload)
            return "skipped"

        # Last look before the provider call, on every try including retries: the person may
        # have sent STOP while the row waited, and the order may have moved on.
        stop = (
            stop_state(self.client, profile_id=str(recipient_id))
            if (
                channel == "whatsapp"
                and recipient_id is not None
                and recipient
                and template_name not in WHATSAPP_OPT_IN_EXEMPT_TEMPLATES
            )
            else "clear"
        )
        lookup_args: dict[str, Any] = {
            "channel": channel,
            "notif_prefs": notif_prefs,
            "template_name": template_name,
            "payload_dict": payload_dict,
        }
        if stop == "unreadable":
            # Cannot tell whether the person sent STOP: never send, never drop. Try again.
            return self._retry_order_lookup(
                row_id, fresh, original_payload, lookup="stop", now=now, **lookup_args
            )
        if stop == "stopped":
            # WhatsApp is held back. Order updates still reach the person by email, once:
            # the fallback row has its own dedupe key, so a retry cannot queue a second one.
            # It is queued from the stored payload, which never carries the phone number.
            queued = self._enqueue_channel_fallback(
                dedupe_key=str(fresh.get("dedupe_key", "")),
                channel=channel,
                failure_kind=FailureKind.PERMANENT,
                notif_prefs=notif_prefs,
                template=template_name,
                payload=original_payload,
                attempts=int(fresh.get("attempts", 0)),
            )
            if not queued:
                return self._retry_order_lookup(
                    row_id, fresh, original_payload, lookup="copy", now=now, **lookup_args
                )
            self.mark_suppressed(row_id, reason="whatsapp_stopped", payload=original_payload)
            return "skipped"
        try:
            stale = stale_reason(self.client, template_name, payload_dict)
        except SendCheckUnavailable:
            return self._retry_order_lookup(
                row_id, fresh, original_payload, lookup="order", now=now, **lookup_args
            )
        if stale is not None:
            self.mark_suppressed(row_id, reason=f"stale_{stale}", payload=original_payload)
            return "skipped"

        if channel == "email" and "pickup_pin" in send_payload:
            # A pickup PIN is never put in an email: the customer reads it on the
            # signed-in order page. The ref check above still suppresses stale rows.
            send_payload = {k: v for k, v in send_payload.items() if k != "pickup_pin"}
            send_payload["pickup_details"] = PIN_PLACEHOLDER_DETAILS

        message = OutboxMessage(
            id=row_id,
            dedupe_key=str(fresh.get("dedupe_key", "")),
            channel=channel,
            template=fresh.get("template") if isinstance(fresh.get("template"), str) else None,
            payload=send_payload,
        )

        try:
            consent_lost = is_marketing_template(
                template_name
            ) and not self._marketing_consent_still_valid(channel, template_name, recipient_id)
        except AlertFactsUnavailable:
            return self._retry_unavailable(row_id, fresh, original_payload, now=now)
        if consent_lost:
            # A STOP (or a revoke) can land while we waited on pacing or resolved secrets.
            # Re-read consent as the last step before the provider call: no send, no fallback.
            self.mark_suppressed(
                row_id, reason="consent_revoked_before_send", payload=original_payload
            )
            return "skipped"

        if template_name == DELIVERED_REPORT_TEMPLATE and recipient_id is not None:
            latest = self.fetch_recipient(str(recipient_id))
            if not latest:
                return "skipped"  # looked at again when the claim lease ends
            prefs = latest.get("notif_prefs")
            if not channel_enabled("email", prefs if isinstance(prefs, dict) else {}):
                self.mark_suppressed(row_id, reason="channel_opt_out", payload=original_payload)
                return "skipped"
        if template_name == DELIVERED_REPORT_TEMPLATE and not order_delivered_email_enabled():
            # Switched off after this was queued (or before a retry): hold it. A suppressed
            # row does not count as sent, so the ordinary message goes as usual.
            self.mark_suppressed(
                row_id, reason="delivered_email_switched_off", payload=original_payload
            )
            return "skipped"

        # Record the attempt under the claim before the provider call; if we no longer own the
        # row, or the marker cannot be written, nothing is sent.
        if not self.mark_send_started(row_id, payload=original_payload, now=now):
            return "skipped"
        result = await adapter.send(message)
        if not result.success and result.failure_kind is FailureKind.UNCERTAIN:
            # Timeout or dropped connection after the request left: the provider may well have
            # accepted it. Never retry and never fall back (either could double-notify): park
            # the row for reconciliation like any other delivery-unknown send.
            logger.error(
                "Provider outcome unknown after transport error; parking without resend",
                extra={"event": "outbox_delivery_unknown", "row_id": row_id, "channel": channel},
            )
            if self._park_unknown(row_id, template=message.template, payload=original_payload):
                return "failed"
            return "skipped"
        if result.success:
            if self.mark_sent(
                row_id,
                payload=original_payload,
                provider_message_id=result.provider_message_id,
            ):
                if alert_email:
                    try:
                        record_announced_price(self.client, send_payload)
                    except Exception:
                        # The email is already out: worst case is one repeat next tick.
                        logger.warning(
                            "Could not record the announced price",
                            extra={"event": "alert_baseline_update_failed", "row_id": row_id},
                        )
                return "sent"
            return "skipped"

        attempts = int(fresh.get("attempts", 0)) + 1
        failure_kind = result.failure_kind or FailureKind.RETRYABLE

        if failure_kind is FailureKind.PERMANENT or attempts >= self._max_attempts:
            # This channel is done; queue the next fallback channel BEFORE marking the row
            # failed so a crash between the two cannot drop the fallback (the fallback row has
            # its own dedupe key, so a re-run never duplicates it). A worker that no longer
            # owns the row must not report it failed.
            copy_queued = self._enqueue_channel_fallback(
                dedupe_key=str(fresh.get("dedupe_key", "")),
                channel=channel,
                failure_kind=failure_kind,
                notif_prefs=notif_prefs,
                template=fresh.get("template") if isinstance(fresh.get("template"), str) else None,
                payload=original_payload,
                attempts=attempts,
            )
            # The fallback row above was queued from the clean payload: the reason
            # belongs to this channel's row only.
            failed_payload = {
                **original_payload,
                FAILURE_REASON_KEY: failure_reason(result),
            }
            if not copy_queued:
                # The next channel could not be queued: say so on the failed row and alert,
                # so staff see an update that reached nobody.
                failed_payload[FAILURE_REASON_KEY] = "email_copy_not_queued"
                logger.error(
                    "Order message failed and its fallback copy could not be queued",
                    extra={"alert": "order_message_not_sent", "row_id": row_id},
                )
            if not self.mark_failed(row_id, attempts=attempts, payload=failed_payload):
                return "skipped"
            if failure_kind is not FailureKind.PERMANENT:
                self._reopen_alert(row_id, template_name, original_payload)
            return "failed"

        delay_seconds = compute_backoff_seconds(
            attempts,
            base_seconds=self._backoff_base_seconds,
        )
        if not self.schedule_retry(
            row_id,
            attempts=attempts,
            next_retry_at=now + timedelta(seconds=delay_seconds),
            payload=original_payload,
        ):
            return "skipped"
        return "retried"

    def _reopen_alert(self, row_id: str, template: str | None, payload: dict[str, Any]) -> None:
        if template is None or not is_alert_email(template):
            return
        try:
            reopen_alert(self.client, template, payload)
        except Exception:
            logger.warning(
                "Could not reopen the alert",
                extra={"event": "alert_reopen_failed", "row_id": row_id},
            )

    def _retry_order_lookup(
        self,
        row_id: str,
        fresh: dict[str, Any],
        original_payload: dict[str, Any],
        *,
        lookup: str,
        now: datetime,
        channel: str,
        notif_prefs: dict[str, Any],
        template_name: str | None,
        payload_dict: dict[str, Any],
    ) -> str:
        """A read or queue step before sending failed: back off; after the last try, never vanish.

        ``lookup`` is "stop" (could not read the person's STOP), "order" (could not read the
        order) or "copy" (could not queue the email copy after a STOP). On the last try an
        email is queued only when the message is certainly still true and allowed (a STOP
        limits WhatsApp only); otherwise the row is marked failed with a reason and an alert.
        """
        attempts = int(fresh.get("attempts", 0)) + 1
        if attempts < self._max_attempts:
            delay = compute_backoff_seconds(attempts, base_seconds=self._backoff_base_seconds)
            self.schedule_retry(
                row_id, attempts=attempts, next_retry_at=now + timedelta(seconds=delay)
            )
            return "retried"
        reason = "order_status_unreadable" if lookup == "order" else "email_copy_not_queued"
        if lookup == "secret":
            reason = "pickup_pin_lookup_failed"
        gift_without_email = lookup == "secret" and template_name == "gift_ready_pickup"
        if gift_without_email:
            # A gift PIN goes to the recipient's phone only: there is no email for it.
            reason = "gift_pickup_code_unreadable"
        elif lookup in ("stop", "secret") and (lookup == "stop" or channel == "whatsapp"):
            if lookup == "stop":
                reason = "stop_unreadable_order_unreadable"
            try:
                stale = stale_reason(self.client, template_name, payload_dict)
            except SendCheckUnavailable:
                stale = "unreadable"
            if stale is None:
                queued = self._enqueue_channel_fallback(
                    dedupe_key=str(fresh.get("dedupe_key", "")),
                    channel=channel,
                    failure_kind=FailureKind.PERMANENT,
                    notif_prefs=notif_prefs,
                    template=template_name,
                    payload=(
                        _code_free_copy(original_payload)
                        if lookup == "secret"
                        else original_payload
                    ),
                    attempts=attempts,
                )
                if queued:
                    self.mark_suppressed(
                        row_id,
                        reason=(
                            "whatsapp_stop_unreadable"
                            if lookup == "stop"
                            else "whatsapp_code_unreadable"
                        ),
                        payload=original_payload,
                    )
                    return "skipped"
                reason = "email_copy_not_queued"
            elif stale != "unreadable":
                self.mark_suppressed(row_id, reason=f"stale_{stale}", payload=original_payload)
                return "skipped"
        logger.error(
            "Order message not sent: a check before sending kept failing",
            extra={"alert": "order_message_not_sent", "row_id": row_id, "reason": reason},
        )
        self.mark_failed(
            row_id,
            attempts=attempts,
            payload={**original_payload, FAILURE_REASON_KEY: reason},
        )
        return "failed"

    def _retry_unavailable(
        self, row_id: str, fresh: dict[str, Any], payload: dict[str, Any], *, now: datetime
    ) -> str:
        """A temporary read failure before sending: back off, then close the row as failed."""
        attempts = int(fresh.get("attempts", 0)) + 1
        template = fresh.get("template") if isinstance(fresh.get("template"), str) else None
        if attempts >= self._max_attempts:
            reason = (
                "alert_lookup_failed" if is_alert_email(template) else "pickup_pin_lookup_failed"
            )
            if self.mark_failed(
                row_id, attempts=attempts, payload={**payload, FAILURE_REASON_KEY: reason}
            ):
                self._reopen_alert(row_id, template, payload)
            return "failed"
        delay = compute_backoff_seconds(attempts, base_seconds=self._backoff_base_seconds)
        self.schedule_retry(row_id, attempts=attempts, next_retry_at=now + timedelta(seconds=delay))
        return "retried"

    def _marketing_consent_still_valid(
        self, channel: str, template_name: str | None, recipient_id: Any
    ) -> bool:
        """Fresh read of the recipient's consent for the final channel; any doubt = False."""
        if recipient_id is None:
            return False
        try:
            fresh_recipient = self.fetch_recipient(str(recipient_id))
        except Exception:
            logger.warning("consent re-check failed; not sending", extra=error_fields())
            return False
        if not fresh_recipient:
            if is_alert_email(template_name):
                raise AlertFactsUnavailable  # a failed read, not a STOP: retry the alert
            return False
        raw = fresh_recipient.get("notif_prefs")
        prefs = raw if isinstance(raw, dict) else {}
        if not marketing_consent_ok(channel, fresh_recipient, prefs, template_name):
            return False
        if template_name in TOPIC_OPT_OUT_TEMPLATES and prefs.get(template_name) is not True:
            return False
        return True

    async def _apply_channel_pace(self, channel: str, *, now: datetime) -> None:
        pace = self._channel_pace_seconds.get(channel, 0.0)
        if pace <= 0:
            return

        last_sent = self._last_send_at.get(channel)
        if last_sent is not None:
            elapsed = (now - last_sent).total_seconds()
            if elapsed < pace:
                await asyncio.sleep(pace - elapsed)

        self._last_send_at[channel] = datetime.now(UTC)


async def run_dispatch_batch(
    supabase: SupabaseService,
    adapters: dict[str, ChannelAdapter],
    *,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> DispatchStats:
    dispatcher = NotificationDispatcher(
        supabase,
        adapters,
        batch_size=batch_size,
        live_channels=live_channels_from_env(),
    )
    return await dispatcher.run_batch()
