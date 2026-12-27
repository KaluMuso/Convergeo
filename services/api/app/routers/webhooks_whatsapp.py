"""Meta WhatsApp Cloud API webhook: verify handshake, delivery status, STOP/START."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol

from app.deps import get_supabase_client
from app.errors import AppError
from app.logging import error_fields
from app.services import whatsapp_consent as consent
from app.services.notifications.dedupe import (
    dedupe_log_fields,
    enqueue_outbox_row,
    split_dedupe_key,
)
from app.services.notifications.dispatcher import (
    EMAIL_WHEN_WHATSAPP_UNAVAILABLE,
    is_marketing_template,
    needs_email_floor,
)
from app.services.notifications.fallback import (
    CHANNEL_WHATSAPP as FALLBACK_CHANNEL_WHATSAPP,
)
from app.services.notifications.fallback import (
    DeliveryContext,
    channel_enabled,
    enqueue_fallback_row,
    evaluate_lifecycle_fallback,
)
from app.services.whatsapp.keywords import read_opt_keyword
from app.services.whatsapp.messages import load_whatsapp_messages
from app.services.whatsapp_inbound import handle_inbound_message
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import PlainTextResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks-whatsapp"])

_VERIFY_TOKEN_ENV = "WHATSAPP_WEBHOOK_VERIFY_TOKEN"
_APP_SECRET_ENV = "WHATSAPP_APP_SECRET"
_APP_SECRET_FALLBACK_ENV = "META_APP_SECRET"

OUTBOX_TABLE = "notification_outbox"
PROFILES_TABLE = "profiles"
CHANNEL_WHATSAPP = "whatsapp"
EVENT_OPT_STOP = "whatsapp_opt_stop"
EVENT_OPT_START = "whatsapp_opt_start"
TEMPLATE_COMPLIANCE_CONFIRMATION = "compliance_confirmation"


_DELIVERY_RANK = {"sent": 1, "delivered": 2, "read": 3, "failed": 0}


def _saved_prefs(stored: Any) -> dict[str, Any]:
    return dict(stored) if isinstance(stored, dict) else {}


def _stopped_prefs(stored: Any) -> dict[str, Any]:
    """STOP on WhatsApp stops WhatsApp only. Every other saved choice, email too, stays."""
    return {**_saved_prefs(stored), "whatsapp": False}


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _verify_token() -> str:
    return os.environ.get(_VERIFY_TOKEN_ENV, "").strip()


def _app_secret() -> str:
    secret = os.environ.get(_APP_SECRET_ENV, "").strip()
    if secret:
        return secret
    return os.environ.get(_APP_SECRET_FALLBACK_ENV, "").strip()


def verify_hub_signature(*, raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Validate Meta ``X-Hub-Signature-256`` (HMAC-SHA256 of raw body)."""
    if not signature_header or not app_secret:
        return False
    prefix = "sha256="
    if not signature_header.startswith(prefix):
        return False
    received = signature_header[len(prefix) :]
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received)


def _normalize_phone_candidates(raw: str) -> list[str]:
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return []
    candidates = [digits]
    if digits.startswith("260"):
        candidates.append(f"+{digits}")
    elif digits.startswith("0") and len(digits) == 10:
        international = f"260{digits[1:]}"
        candidates.extend([international, f"+{international}"])
    if not digits.startswith("+"):
        candidates.append(f"+{digits}")
    # Preserve order, drop duplicates.
    seen: set[str] = set()
    ordered: list[str] = []
    for value in candidates:
        if value not in seen:
            seen.add(value)
            ordered.append(value)
    return ordered


def _map_whatsapp_status(wa_status: str) -> tuple[str, str] | None:
    normalized = wa_status.strip().lower()
    if normalized == "failed":
        return "failed", "failed"
    if normalized == "undelivered":
        return "failed", "undelivered"
    if normalized in {"sent", "delivered", "read"}:
        return "sent", normalized
    return None


def _delivery_should_advance(current: str | None, incoming: str) -> bool:
    if not current:
        return True
    current_rank = _DELIVERY_RANK.get(current.lower(), -1)
    incoming_rank = _DELIVERY_RANK.get(incoming.lower(), -1)
    return incoming_rank > current_rank


def _extract_data(response: object | None) -> Any:
    if response is None:
        return None
    return getattr(response, "data", None)


def _find_outbox_by_message_id(client: Any, message_id: str) -> dict[str, Any] | None:
    response = (
        client.table(OUTBOX_TABLE)
        .select("*")
        .eq("channel", CHANNEL_WHATSAPP)
        .contains("payload", {"whatsapp_message_id": message_id})
        .limit(1)
        .execute()
    )
    data = _extract_data(response)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _apply_status_update(client: Any, row: dict[str, Any], wa_status: str) -> bool:
    """Update outbox status from a WhatsApp delivery callback; idempotent."""
    mapped = _map_whatsapp_status(wa_status)
    if mapped is None:
        return False

    target_status, delivery_status = mapped
    row_id = str(row.get("id", ""))
    if not row_id:
        return False

    current_status = str(row.get("status", ""))
    payload = row.get("payload")
    payload_dict = dict(payload) if isinstance(payload, dict) else {}
    current_delivery = payload_dict.get("delivery_status")
    if isinstance(current_delivery, str):
        current_delivery_str: str | None = current_delivery
    else:
        current_delivery_str = None

    status_unchanged = current_status == target_status
    delivery_unchanged = not _delivery_should_advance(
        current_delivery_str,
        delivery_status,
    )
    if status_unchanged and delivery_unchanged:
        return False

    merged_payload = {**payload_dict, "delivery_status": delivery_status}
    update_body: dict[str, Any] = {"payload": merged_payload}
    if current_status != target_status:
        update_body["status"] = target_status

    client.table(OUTBOX_TABLE).update(update_body).eq("id", row_id).execute()
    return True


def _parse_row_timestamp(row: dict[str, Any], key: str) -> datetime | None:
    raw = row.get(key)
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def _fetch_notif_prefs(client: Any, recipient_id: str) -> dict[str, Any]:
    response = (
        client.table(PROFILES_TABLE)
        .select("notif_prefs")
        .eq("id", recipient_id)
        .maybe_single()
        .execute()
    )
    row = _extract_data(response)
    if isinstance(row, dict):
        prefs = row.get("notif_prefs")
        if isinstance(prefs, dict):
            return prefs
    return {}


def _maybe_enqueue_lifecycle_fallback(
    client: Any,
    row: dict[str, Any],
    *,
    delivery_status: str,
) -> None:
    """After a WhatsApp delivery failure webhook, queue the email fallback (SMS is parked)."""
    dedupe_key = str(row.get("dedupe_key", ""))
    event_type, entity_id = split_dedupe_key(dedupe_key)
    if not event_type or not entity_id:
        logger.warning(
            "whatsapp lifecycle fallback skipped: malformed dedupe_key",
            extra={**dedupe_log_fields(dedupe_key), "outbox_id": row.get("id")},
        )
        return

    payload = row.get("payload")
    payload_dict = dict(payload) if isinstance(payload, dict) else {}
    # Vendor-addressed templates carry `owner_user_id` instead of `recipient_id`; without
    # the fallback their STOP / channel preferences were never read.
    recipient_id = payload_dict.get("recipient_id") or payload_dict.get("owner_user_id")
    notif_prefs = _fetch_notif_prefs(client, str(recipient_id)) if recipient_id else {}

    whatsapp_opt_in = payload_dict.get("whatsapp_opt_in", True)
    if not isinstance(whatsapp_opt_in, bool):
        whatsapp_opt_in = True

    sent_at = _parse_row_timestamp(row, "updated_at") or _parse_row_timestamp(row, "created_at")
    context = DeliveryContext(
        channel=FALLBACK_CHANNEL_WHATSAPP,
        whatsapp_opt_in=whatsapp_opt_in,
        delivery_status=delivery_status,
        sent_at=sent_at,
    )
    template = row.get("template")
    template_name = template if isinstance(template, str) else None
    decision = evaluate_lifecycle_fallback(
        context, notif_prefs, email_floor=needs_email_floor(template_name)
    )
    if decision.next_channel is None:
        return

    if is_marketing_template(template_name) and not channel_enabled(
        FALLBACK_CHANNEL_WHATSAPP, notif_prefs
    ):
        # STOP (or an off toggle) opts the person out of WhatsApp marketing; a failed
        # send must not turn into an SMS/email they never agreed to.
        return
    if template_name in EMAIL_WHEN_WHATSAPP_UNAVAILABLE and decision.next_channel == "sms":
        # Digests and nudges have no SMS body: email or nothing, never SMS.
        if not channel_enabled("email", notif_prefs):
            return
        decision = replace(decision, next_channel="email")
    final_channel = decision.next_channel
    if (
        final_channel is None
        or is_marketing_template(template_name)
        and not channel_enabled(final_channel, notif_prefs)
    ):
        return
    try:
        enqueue_fallback_row(
            client,
            event_type=event_type,
            entity_id=entity_id,
            decision=decision,
            template=template if isinstance(template, str) else None,
            payload=payload_dict,
            attempts=int(row.get("attempts", 0)),
        )
    except Exception:
        logger.warning(
            "Failed to enqueue WhatsApp lifecycle fallback",
            extra={**error_fields(), "outbox_id": row.get("id"), **dedupe_log_fields(dedupe_key)},
        )


def _profiles_with_phone(client: Any, phone: str) -> list[dict[str, Any]]:
    """Every profile that carries this number. ``profiles.phone`` is not unique."""
    found: dict[str, dict[str, Any]] = {}
    for candidate in _normalize_phone_candidates(phone):
        rows = _extract_data(
            client.table(PROFILES_TABLE)
            .select("id,phone,locale,notif_prefs")
            .eq("phone", candidate)
            .execute()
        )
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and row.get("id"):
                found.setdefault(str(row["id"]), row)
    return list(found.values())


def _resolve_unique_profile_by_phone(client: Any, phone: str) -> dict[str, Any] | None:
    """Profile for the sender, or None when absent OR ambiguous (duplicate profiles.phone).

    ``profiles.phone`` is neither verified nor unique, so more than one match is treated
    as ambiguous: the message is stored for admin but never auto-answered.
    """
    found: dict[str, dict[str, Any]] = {}
    for candidate in _normalize_phone_candidates(phone):
        try:
            response = (
                client.table(PROFILES_TABLE)
                .select("id,phone,locale")
                .eq("phone", candidate)
                .limit(2)
                .execute()
            )
        except Exception:
            logger.warning("whatsapp inbound profile lookup failed", extra=error_fields())
            return None
        rows = _extract_data(response)
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                found[row["id"]] = row
    if len(found) != 1:
        return None
    return next(iter(found.values()))


def _resolve_compliance_message(
    locale: str,
    *,
    kind: Literal["stop", "start"],
) -> tuple[str, str]:
    """The confirmation text and the language it is really in (English when we have no other)."""
    key = "stopConfirmation" if kind == "stop" else "startConfirmation"
    for candidate in (locale.strip().lower(), "en"):
        messages = load_whatsapp_messages(candidate)
        compliance = messages.get("compliance")
        if isinstance(compliance, dict):
            value = compliance.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip(), candidate
    msg = f"missing compliance message for {kind}"
    raise KeyError(msg)


def _enqueue_opt_confirmation(
    client: Any,
    *,
    profile: dict[str, Any],
    inbound_message_id: str,
    kind: Literal["stop", "start"],
) -> Literal["queued", "duplicate", "unavailable"]:
    """Queue the STOP/START confirmation; its unique dedupe key doubles as the replay guard.

    ``queued`` = first time this inbound message id was seen; ``duplicate`` = Meta redelivered
    it (or we already processed it); ``unavailable`` = could not claim (no phone, missing
    copy, DB error), so the caller cannot prove the message is new.
    """
    profile_id = str(profile.get("id", ""))
    phone = profile.get("phone")
    if not profile_id or not isinstance(phone, str) or not phone.strip():
        return "unavailable"

    locale = profile.get("locale")
    locale_str = locale.strip().lower() if isinstance(locale, str) and locale.strip() else "en"
    try:
        confirmation_body, text_locale = _resolve_compliance_message(locale_str, kind=kind)
    except KeyError:
        logger.warning(
            "whatsapp opt confirmation skipped: missing i18n copy",
            extra={"profile_id": profile_id, "kind": kind, "locale": locale_str},
        )
        return "unavailable"

    event_type = EVENT_OPT_STOP if kind == "stop" else EVENT_OPT_START
    try:
        inserted = enqueue_outbox_row(
            client,
            event_type=event_type,
            entity_id=inbound_message_id,
            channel=CHANNEL_WHATSAPP,
            template=TEMPLATE_COMPLIANCE_CONFIRMATION,
            payload={
                "recipient_id": profile_id,
                "to": phone.strip(),
                # The template must be in the language of the text, not of the profile.
                "locale": text_locale,
                "confirmation_body": confirmation_body,
            },
        )
    except Exception:
        logger.warning(
            "Failed to enqueue WhatsApp opt confirmation",
            extra={
                **error_fields(),
                "profile_id": profile_id,
                "inbound_message_id_tail": _id_tail(inbound_message_id),
                "kind": kind,
            },
        )
        return "unavailable"
    return "queued" if inserted is not None else "duplicate"


def _write_notif_prefs(
    client: Any,
    profile_id: str,
    prefs: dict[str, Any],
    *,
    opted_in: bool,
    stop_at_iso: str | None = None,
    phone: str | None = None,
) -> bool:
    """Write the prefs; True when a row was updated (False = a newer-or-equal STOP held it).

    When ``phone`` is given the write only lands while that is still the number on the profile:
    a keyword sent from a number that has since been replaced cannot change the new number's
    consent (a STOP needs no protection of its own, the replacement already withdrew consent).
    """
    # START is an explicit opt-in (timestamped); STOP clears the recorded opt-in.
    # The keyword came from ``phone``, so the write only lands while that is still the number on
    # the profile: a START sent from a number that has since been replaced cannot consent the new
    # one (a STOP needs no protection of its own, the replacement already withdrew consent).
    opt_in_at = datetime.now(UTC).isoformat() if opted_in else None
    values: dict[str, Any] = {"notif_prefs": prefs, "whatsapp_opt_in_at": opt_in_at}
    if stop_at_iso is not None:
        # The STOP time goes in the same UPDATE as the opt-out so the decision and its
        # ordering are one atomic write; START refuses anything not newer than this.
        values[consent.STOP_MARKER_COLUMN] = stop_at_iso
    if stop_at_iso is None:
        plain = client.table(PROFILES_TABLE).update(values).eq("id", profile_id)
        if phone:
            plain = plain.eq("phone", phone)
        plain.execute()
        return True
    try:
        # One conditional UPDATE: the opt-out and the watermark advance together, and only when
        # no newer STOP is already stored. The database decides, so two STOPs racing each other
        # (or a stale read) can never move the watermark backwards. Zero rows updated means a
        # newer-or-equal STOP already holds the opt-out, which is the state we want.
        stop_query = client.table(PROFILES_TABLE).update(values).eq("id", profile_id)
        if phone:
            stop_query = stop_query.eq("phone", phone)
        response = stop_query.or_(consent.stop_marker_older_filter(stop_at_iso)).execute()
        return bool(getattr(response, "data", None))
    except Exception:
        # Column not deployed yet: the opt-out itself must still apply (safe direction).
        # No exc_info: a Postgres error can quote the profile row (phone included).
        logger.warning(
            "whatsapp stop marker write failed; applying opt-out alone", extra=error_fields()
        )
        values.pop(consent.STOP_MARKER_COLUMN, None)
        fallback = client.table(PROFILES_TABLE).update(values).eq("id", profile_id)
        if phone:
            fallback = fallback.eq("phone", phone)
        fallback.execute()
        return True


def _whatsapp_pref_is_on(client: Any, profile_id: str) -> bool:
    """True if WhatsApp is switched on for the profile, or we cannot tell (fail safe)."""
    try:
        response = (
            client.table(PROFILES_TABLE)
            .select("notif_prefs")
            .eq("id", profile_id)
            .maybe_single()
            .execute()
        )
    except Exception:
        return True
    row = getattr(response, "data", None)
    if not isinstance(row, dict):
        return True
    prefs = row.get("notif_prefs")
    return not isinstance(prefs, dict) or prefs.get("whatsapp") is True


_START_WRITE_ATTEMPTS = 4


def _write_stop(client: Any, profile: dict[str, Any], *, stop_at_iso: str) -> bool:
    """Switch WhatsApp off on the CURRENT row; False when a newer-or-equal STOP already holds it.

    Compare-and-set like START, so an email choice changed a moment ago is not written back
    from an older read. WhatsApp must go off in every case: when the row cannot be read, or
    keeps changing, the last value we read is written without the comparison.
    """
    profile_id = str(profile["id"])
    phone = profile.get("phone")
    current = profile.get("notif_prefs")
    for _ in range(_START_WRITE_ATTEMPTS):
        try:
            query = (
                client.table(PROFILES_TABLE)
                .update(
                    {
                        "notif_prefs": _stopped_prefs(current),
                        "whatsapp_opt_in_at": None,
                        consent.STOP_MARKER_COLUMN: stop_at_iso,
                    }
                )
                .eq("id", profile_id)
            )
            if isinstance(phone, str) and phone:
                query = query.eq("phone", phone)
            if isinstance(current, dict):
                query = query.eq("notif_prefs", json.dumps(current, separators=(",", ":")))
            update = query.or_(consent.stop_marker_older_filter(stop_at_iso)).execute()
            if getattr(update, "data", None):
                return True
            response = (
                client.table(PROFILES_TABLE)
                .select("notif_prefs")
                .eq("id", profile_id)
                .maybe_single()
                .execute()
            )
        except Exception:
            logger.warning("whatsapp stop write failed; writing it plainly", extra=error_fields())
            break
        row = getattr(response, "data", None)
        if not isinstance(row, dict):
            break
        if row.get("notif_prefs") == current:
            break  # not a settings change: a newer STOP or a new number holds the row
        current = row.get("notif_prefs")
    return _write_notif_prefs(
        client,
        profile_id,
        _stopped_prefs(current),
        opted_in=False,
        stop_at_iso=stop_at_iso,
        phone=phone if isinstance(phone, str) else None,
    )


def _write_start_prefs(
    client: Any,
    profile_id: str,
    prefs: dict[str, Any] | None = None,
    *,
    start_at_iso: str,
    phone: str | None = None,
    opt_in_at_iso: str | None = None,
) -> bool:
    """Re-subscribe WhatsApp only, on the CURRENT row, unless a STOP at/after ``start_at_iso``.

    The UPDATE is a compare-and-set: it matches only while the stored ``notif_prefs`` still
    equal what we just read, and only while the STOP marker is missing or older than the START.
    So a STOP (or a settings change) landing between our read and write makes the database
    refuse the write; we then re-read and merge ONLY the WhatsApp flag into the fresh value,
    never replacing the whole object with a stale copy. Returns False when a STOP won. If the
    marker column is missing the write errors and START fails closed. ``prefs`` is unused and
    kept for call compatibility. If the row keeps changing for every attempt, START is ignored.
    """
    opt_in_at = opt_in_at_iso or datetime.now(UTC).isoformat()
    for _ in range(_START_WRITE_ATTEMPTS):
        response = (
            client.table(PROFILES_TABLE)
            .select("notif_prefs")
            .eq("id", profile_id)
            .maybe_single()
            .execute()
        )
        row = getattr(response, "data", None)
        if not isinstance(row, dict):
            raise RuntimeError("profile unreadable while applying START")
        current = row.get("notif_prefs")
        merged = {**_saved_prefs(current), "whatsapp": True}
        query = (
            client.table(PROFILES_TABLE)
            .update({"notif_prefs": merged, "whatsapp_opt_in_at": opt_in_at})
            .eq("id", profile_id)
        )
        if phone:
            # Only while the keyword's number is still the profile's number.
            query = query.eq("phone", phone)
        if isinstance(current, dict):
            # PostgREST needs a JSON literal for a jsonb comparison, not a Python repr.
            query = query.eq("notif_prefs", json.dumps(current, separators=(",", ":")))
        update = query.or_(consent.stop_marker_older_filter(start_at_iso)).execute()
        if getattr(update, "data", None):
            return True
        # Refused: either a STOP at/after us holds the marker (we lose) or prefs changed (retry).
        if consent.profile_stop_at_or_after(
            client, profile_id=profile_id, occurred_at_iso=start_at_iso
        ):
            return False
    # The profile kept changing under us: ignore this START (fail closed); the person can resend.
    return False


#: A START older than this is a late redelivery, not the person typing it now.
_START_MAX_AGE_SECONDS = 600


def _start_is_fresh(message_timestamp: str | None, *, now: datetime) -> bool:
    """True only for a START whose Meta timestamp (epoch seconds) is recent. Fails closed."""
    try:
        sent_at = datetime.fromtimestamp(int(str(message_timestamp)), tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return False
    age = (now - sent_at).total_seconds()
    return -60 <= age <= _START_MAX_AGE_SECONDS


def _same_instant(left: Any, right: str) -> bool:
    """True when two stored/written timestamps are the same instant, whatever their format."""
    if not isinstance(left, str):
        return False
    try:
        return datetime.fromisoformat(left) == datetime.fromisoformat(right)
    except ValueError:
        return False


def _revert_start(client: Any, profile_id: str, *, opt_in_at_iso: str, saved: Any) -> None:
    """Undo THIS unverified START: switch WhatsApp off and leave SMS and email as they were.

    The post-write check fails closed, so it also fires when a consent lookup merely failed;
    wiping the other channels then would silently drop unrelated consents. The revert only
    applies while the subscription on the row is the one this START wrote (its opt-in time), so
    a newer START that re-subscribed meanwhile is never undone. Same compare-and-set shape as the
    START write; if the row keeps changing under us, or cannot be read, WhatsApp is switched
    off with the last settings we read (``saved`` to begin with).
    """
    current = saved
    for _ in range(_START_WRITE_ATTEMPTS):
        response = (
            client.table(PROFILES_TABLE)
            .select("notif_prefs, whatsapp_opt_in_at")
            .eq("id", profile_id)
            .maybe_single()
            .execute()
        )
        row = getattr(response, "data", None)
        if not isinstance(row, dict):
            break
        if not _same_instant(row.get("whatsapp_opt_in_at"), opt_in_at_iso):
            return  # another START (or a STOP) owns the row now
        current = row.get("notif_prefs")
        if not isinstance(current, dict):
            break
        reverted = {**current, "whatsapp": False}
        update = (
            client.table(PROFILES_TABLE)
            .update({"notif_prefs": reverted, "whatsapp_opt_in_at": None})
            .eq("id", profile_id)
            .eq("whatsapp_opt_in_at", opt_in_at_iso)
            .eq("notif_prefs", json.dumps(current, separators=(",", ":")))
            .execute()
        )
        if getattr(update, "data", None):
            return
    _write_notif_prefs(client, profile_id, _stopped_prefs(current), opted_in=False)


def _ignore_start(profile_id: str, *, reason: str) -> bool:
    logger.info(
        "whatsapp START ignored",
        extra={"event": "opt_start_ignored", "profile_id": profile_id, "reason": reason},
    )
    return True


def _handle_opt_keyword(
    client: Any,
    *,
    phone: str,
    keyword: str,
    inbound_message_id: str | None = None,
    message_timestamp: str | None = None,
) -> bool:
    kind = read_opt_keyword(keyword)
    if kind is None:
        return False

    profiles = _profiles_with_phone(client, phone)
    if not profiles:
        logger.info(
            "whatsapp support inbound",
            extra={
                "event": "unknown_sender",
                "from_phone_masked": _mask_phone(phone),
                "keyword": kind,
            },
        )
        return True

    profile = profiles[0]
    profile_id = str(profile["id"])
    event_iso = consent.meta_timestamp_iso(message_timestamp)
    profile_phone = profile.get("phone") if isinstance(profile.get("phone"), str) else None

    if kind == "stop":
        # STOP always applies: idempotent and the safe direction. Record it first so a START
        # sent before it can never re-subscribe the person later.
        stop_recorded = "recorded"
        if inbound_message_id:
            stop_recorded = consent.record_consent_event(
                client,
                wa_message_id=inbound_message_id,
                from_phone=phone,
                profile_id=profile_id,
                kind="stop",
                keyword=keyword.strip(),
                occurred_at_iso=event_iso or datetime.now(UTC).isoformat(),
            )
        # Apply the opt-out immediately, whatever happened to the ledger write. The STOP's
        # time is stored on the profile in the same write, so an older START can never
        # re-enable it even while the ledger row is still missing.
        stop_iso = event_iso or datetime.now(UTC).isoformat()
        stop_applied = _write_stop(client, profile, stop_at_iso=stop_iso)
        for other in profiles[1:]:
            # The number is saved on more than one account: the person meant all of them.
            _write_stop(client, other, stop_at_iso=stop_iso)
        if stop_recorded == "unavailable":
            # The STOP is in force but not on the ledger: an older START could still pass the
            # STOP check later. Fail the webhook so Meta redelivers and the ledger row lands.
            raise RuntimeError("whatsapp STOP applied but consent ledger write failed")
        # A replayed STOP can be superseded by a newer START (the conditional write then touches
        # no row). Never promise "unsubscribed" while WhatsApp is actually on.
        if inbound_message_id and (stop_applied or not _whatsapp_pref_is_on(client, profile_id)):
            _enqueue_opt_confirmation(
                client, profile=profile, inbound_message_id=inbound_message_id, kind="stop"
            )
    else:
        if len(profiles) > 1:
            # Nobody can tell which account said yes, so none is switched on.
            return _ignore_start(profile_id, reason="number_on_several_accounts")
        # START re-subscribes WhatsApp only, and only when it is provably new, current and not
        # older than a STOP: unusable timestamp, redelivery, stale message, or a STOP at the
        # same time or later all mean "ignore" (STOP wins).
        if (
            not inbound_message_id
            or event_iso is None
            or not _start_is_fresh(message_timestamp, now=datetime.now(UTC))
        ):
            return _ignore_start(profile_id, reason="stale_or_unverifiable")
        recorded = consent.record_consent_event(
            client,
            wa_message_id=inbound_message_id,
            from_phone=phone,
            profile_id=profile_id,
            kind="start",
            keyword=keyword.strip(),
            occurred_at_iso=event_iso,
        )
        if recorded != "recorded":
            return _ignore_start(profile_id, reason=f"event_{recorded}")
        if consent.stop_at_or_after(
            client, profile_id=profile_id, occurred_at_iso=event_iso
        ) or consent.profile_stop_at_or_after(
            client, profile_id=profile_id, occurred_at_iso=event_iso
        ):
            return _ignore_start(profile_id, reason="stop_wins")
        # Never switch SMS or email on: those are separate consents the person controls.
        prefs = {**_saved_prefs(profile.get("notif_prefs")), "whatsapp": True}
        opt_in_at = datetime.now(UTC).isoformat()
        try:
            applied = _write_start_prefs(
                client,
                profile_id,
                prefs,
                start_at_iso=event_iso,
                phone=profile_phone,
                opt_in_at_iso=opt_in_at,
            )
        except Exception:
            # Release the replay marker so the 5xx makes Meta redeliver and the retry can finish.
            consent.release_consent_event(client, wa_message_id=inbound_message_id)
            raise
        if not applied:
            return _ignore_start(profile_id, reason="stop_wins_at_write")
        # STOP and START are not serialized by a transaction, so verify after the write: a STOP
        # recorded meanwhile (its own write may have landed before ours) must still win.
        if consent.stop_at_or_after(
            client, profile_id=profile_id, occurred_at_iso=event_iso
        ) or consent.profile_stop_at_or_after(
            client, profile_id=profile_id, occurred_at_iso=event_iso
        ):
            _revert_start(client, profile_id, opt_in_at_iso=opt_in_at, saved=prefs)
            return _ignore_start(profile_id, reason="stop_won_race")
        # Only now promise the subscription.
        _enqueue_opt_confirmation(
            client, profile=profile, inbound_message_id=inbound_message_id, kind="start"
        )
    logger.info(
        "whatsapp opt keyword applied",
        extra={
            "event": "opt_keyword",
            "profile_id": str(profile["id"]),
            "keyword": kind,
        },
    )
    return True


def _mask_phone(phone: str) -> str:
    """Last 3 digits only, for logs (never the full number)."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return f"***{digits[-3:]}" if digits else "unknown"


def _id_tail(value: object) -> str | None:
    """Last 6 characters of a WhatsApp message id. A wamid base64-encodes the phone number."""
    return value[-6:] if isinstance(value, str) and value else None


def _log_unknown_inbound(*, phone: str, message: dict[str, Any]) -> None:
    """Log that an unmatched inbound message arrived, never what it said.

    The message text is customer content and can hold names, numbers or addresses, so only its
    length is logged. The type and masked sender are enough to count and triage.
    """
    body_length: int | None = None
    text = message.get("text")
    if isinstance(text, dict):
        raw_body = text.get("body")
        if isinstance(raw_body, str):
            body_length = len(raw_body)
    logger.info(
        "whatsapp support inbound",
        extra={
            "event": "unknown_inbound",
            "from_phone_masked": _mask_phone(phone),
            "message_type": message.get("type"),
            "body_length": body_length,
            "message_id_tail": _id_tail(message.get("id")),
        },
    )


_LOG_UNSAFE = re.compile(r"[^A-Za-z0-9 .,:;_()'/-]")
_TAIL_UNSAFE = re.compile(r"[^A-Za-z0-9=+/_-]")
# 7+ digits even when split by spaces or punctuation (a phone number typed any way).
_DIGIT_RUN = re.compile(r"\d(?:[ .,:;_()'/-]*\d){6,}")
_WAMID = re.compile(r"(?i)wamid\S*")


def _log_safe(value: str, limit: int) -> str:
    """Make Meta-supplied text safe to put in a log line.

    A full message id is replaced first, then anything outside a plain-text allowlist is
    dropped (no newlines, quotes, braces, ``=`` or control characters, so a title cannot forge
    a second log line or extra key=value pairs), then any run of 7+ digits is masked even when
    separated by spaces or punctuation (a phone number), and only then is it truncated.
    """
    cleaned = _WAMID.sub("id", value)
    cleaned = _LOG_UNSAFE.sub(" ", cleaned)
    cleaned = " ".join(cleaned.split())
    cleaned = _DIGIT_RUN.sub("#", cleaned)
    return cleaned[:limit]


def _status_error_summary(item: dict[str, Any]) -> list[dict[str, Any]]:
    """Meta error code + title for a status callback, safe to log.

    Only the numeric code and the short title. Never recipient_id, the free-text message
    or error_data.details (those can echo a phone number), and never any token.
    """
    errors = item.get("errors")
    if not isinstance(errors, list):
        return []
    summary: list[dict[str, Any]] = []
    for err in errors[:5]:
        if not isinstance(err, dict):
            continue
        code = err.get("code")
        title = err.get("title")
        summary.append(
            {
                "code": code
                if isinstance(code, int) and not isinstance(code, bool) and 0 <= code <= 9_999_999
                else None,
                "title": _log_safe(title, 120) if isinstance(title, str) else None,
            }
        )
    return summary


def _status_meta_timestamp(item: dict[str, Any]) -> int | None:
    """Meta's own time for this status event (unix seconds), or None when absent."""
    raw = item.get("timestamp")
    try:
        value = int(raw) if isinstance(raw, (str, int)) and not isinstance(raw, bool) else None
    except ValueError:
        return None
    return value if value is not None and 0 < value <= 9_999_999_999 else None


def _status_pricing_category(item: dict[str, Any]) -> str | None:
    pricing = item.get("pricing")
    if not isinstance(pricing, dict):
        return None
    category = pricing.get("category")
    return _log_safe(category, 32).replace(" ", "_") if isinstance(category, str) else None


def _unmatched_status_message(item: dict[str, Any], *, message_id: str, status: str) -> str:
    """One-line, formatter-proof text for a status that matches no outbox row.

    JsonFormatter prints only a fixed list of ``extra`` fields, so everything an operator
    needs has to be in the message text itself. Only the 6-character id tail, Meta's own
    status time, the pricing category and the numeric error code and short title go in. Never
    the full message id (it encodes the phone number), recipient_id, error text or details.
    """
    errors = _status_error_summary(item)
    rendered_errors = ",".join(f"{e['code']}:{e['title']}" for e in errors) or "none"
    return (
        "whatsapp status for unknown outbox message "
        f"status={_log_safe(status.strip().lower(), 24).replace(' ', '_')} "
        f"id_tail={_TAIL_UNSAFE.sub('_', _id_tail(message_id) or '')} "
        f"meta_ts={_status_meta_timestamp(item)} category={_status_pricing_category(item)} "
        f"meta_errors={rendered_errors}"
    )


def _process_statuses(client: Any, statuses: list[Any]) -> None:
    for item in statuses:
        if not isinstance(item, dict):
            continue
        message_id = item.get("id")
        status = item.get("status")
        if not isinstance(message_id, str) or not isinstance(status, str):
            continue
        row = _find_outbox_by_message_id(client, message_id)
        if row is None:
            logger.warning(
                _unmatched_status_message(item, message_id=message_id, status=status),
                extra={
                    # A wamid base64-encodes the recipient number: keep only a short tail.
                    "whatsapp_message_id_tail": _id_tail(message_id),
                    "status": _log_safe(status.strip().lower(), 24).replace(" ", "_"),
                    "meta_errors": _status_error_summary(item),
                    "meta_timestamp": _status_meta_timestamp(item),
                },
            )
            continue
        updated = _apply_status_update(client, row, status)
        normalized = status.strip().lower()
        if normalized in {"failed", "undelivered"} and updated:
            mapped = _map_whatsapp_status(status)
            if mapped is not None:
                _, delivery_status = mapped
                _maybe_enqueue_lifecycle_fallback(
                    client,
                    row,
                    delivery_status=delivery_status,
                )


def _process_messages(client: Any, messages: list[Any]) -> None:
    for item in messages:
        if not isinstance(item, dict):
            continue
        sender = item.get("from")
        if not isinstance(sender, str) or not re.search(r"\d", sender):
            # Meta can leave the phone number out (for example for someone who uses a WhatsApp
            # username). Without a number there is nobody to match, so a STOP or START is not
            # applied to any profile, nothing is stored or sent, and the event is only logged
            # (masked). A message id that is not a number is never used to look anyone up.
            _log_unknown_inbound(phone="unknown", message=item)
            continue

        text = item.get("text")
        body = text.get("body") if isinstance(text, dict) else None
        button = item.get("button")
        if body is None and isinstance(button, dict):
            # A tap on a template's "Stop" button arrives with the button's own text.
            body = button.get("text")
        inbound_message_id = item.get("id")
        message_id = inbound_message_id if isinstance(inbound_message_id, str) else None
        if isinstance(body, str) and _handle_opt_keyword(
            client,
            phone=sender,
            keyword=body,
            inbound_message_id=message_id,
            message_timestamp=str(item.get("timestamp")) if item.get("timestamp") else None,
        ):
            continue

        from app.services.whatsapp.inbound import handle_vendor_whatsapp

        if handle_vendor_whatsapp(client, phone=sender, message=item):
            continue

        outcome = handle_inbound_message(
            client,
            sender=sender,
            item=item,
            profile=_resolve_unique_profile_by_phone(client, sender),
            load_messages=load_whatsapp_messages,
        )
        if outcome == "disabled":
            _log_unknown_inbound(phone=sender, message=item)


def _process_webhook_payload(client: Any, payload: dict[str, Any]) -> None:
    if payload.get("object") != "whatsapp_business_account":
        return
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            statuses = value.get("statuses")
            if isinstance(statuses, list):
                _process_statuses(client, statuses)
            messages = value.get("messages")
            if isinstance(messages, list):
                _process_messages(client, messages)


@router.get("/whatsapp")
async def whatsapp_verify(
    hub_mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    hub_verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    hub_challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> Response:
    """Meta webhook subscription verification (challenge echo)."""
    expected = _verify_token()
    if (
        hub_mode == "subscribe"
        and hub_verify_token
        and expected
        and hub_verify_token == expected
        and hub_challenge is not None
    ):
        return PlainTextResponse(content=hub_challenge)
    raise AppError(
        code="forbidden",
        message="WhatsApp webhook verification failed",
        http_status=403,
    )


@router.post("/whatsapp")
async def whatsapp_webhook(
    request: Request,
    supabase: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> dict[str, str]:
    """Inbound WhatsApp events: delivery status + STOP/START opt keywords."""
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    secret = _app_secret()
    if not verify_hub_signature(
        raw_body=raw_body,
        signature_header=signature,
        app_secret=secret,
    ):
        raise AppError(
            code="forbidden",
            message="Invalid WhatsApp webhook signature",
            http_status=403,
        )

    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AppError(
            code="validation_error",
            message="Invalid WhatsApp webhook JSON body",
            http_status=422,
        ) from exc

    if isinstance(parsed, dict):
        _process_webhook_payload(supabase.client, parsed)

    return {"status": "ok"}
