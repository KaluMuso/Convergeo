"""Buyer email when a goods order is marked delivered: what to do, and by when.

Queued from the one place every order transition ends (``state.transition_order`` ->
``lifecycle.notify_order_transition``), so each path that can mark an order delivered is
covered. Default OFF: with ``ORDER_DELIVERED_EMAIL_ENABLED`` unset nothing is read or queued.

The row has its own event name and template (one per order by ``UNIQUE(dedupe_key)``).
The ``order_delivered`` template also writes the bell rows and goes to WhatsApp; this email
must not add to or change either. Its key must also stay apart from ``order_delivered:{id}:email``,
which the WhatsApp row's own email fallback needs when this email is held back or refused.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.notifications.dedupe import build_dedupe_key, enqueue_outbox_row, split_dedupe_key
from app.services.orders.email_context import order_links

logger = logging.getLogger(__name__)

ORDER_DELIVERED_EMAIL_ENV = "ORDER_DELIVERED_EMAIL_ENABLED"
ORDER_DELIVERED_EVENT = "order_delivered"
#: Event of a vendor's own status change. Hyphens, unlike the template's name.
STATUS_CHANGE_EVENT = "order-status-changed"
DELIVERED_REPORT_EVENT = "order_delivered_report"
DELIVERED_REPORT_TEMPLATE = "order_delivered_report"
DELIVERY_UNKNOWN_ACTION = "order.delivered_email_unknown"
MESSAGE_PARKED_ACTION = "order.delivered_message_parked"
#: Follows a "parked" entry whose email was then sent, so staff do not act on it.
MESSAGE_NOT_NEEDED_ACTION = "order.delivered_message_not_needed"
#: How long the ordinary "delivered" message waits for this email to be sent or refused.
#: Past it, the message is parked for staff, never sent by itself. Well beyond the retries
#: (five attempts take about 15 minutes) and well inside the report window.
DELIVERED_EMAIL_MAX_WAIT = timedelta(hours=2)
#: The wait counts time the dispatcher kept looking. A longer break than this (an outage)
#: starts it again, so a backlog is not parked on its first look.
HELD_BREAK = timedelta(minutes=30)
RECIPIENT_UNREADABLE = "delivered_email_recipient_unreadable"
NEAR_LIMIT = timedelta(minutes=10)
#: In a stored wait: this row was chosen for parking, so it is never sent by itself.
PARKING_MARK = "parking"
#: How much longer a staff entry that cannot be written is retried, past the maximum wait.
NOTE_GRACE = timedelta(minutes=30)
PARKED_REASON = "delivered_email_still_pending"
HELD_KEY = "_delivered_email_hold"
# Faulty or wrong items go to the return page: it is the form that opens a return. The
# "Report a problem" form is only for an order that never arrived.
# Heading of that form on the customer order page.
REPORT_FORM_ANCHOR = "report-problem-heading"


def order_delivered_email_enabled() -> bool:
    """Exact string ``true`` turns the delivered email on; default OFF."""
    return os.environ.get(ORDER_DELIVERED_EMAIL_ENV, "").strip().lower() == "true"


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return [data] if isinstance(data, dict) else []


def report_window_hours() -> int:
    """Hours after delivery in which a report is both accepted and ahead of the release.

    Two clocks start at delivery: the window in which faulty/wrong reports are accepted
    (``REPORT_WINDOW_HOURS``) and the escrow release timer (``platform_config``, editable by
    admins). The earlier of the two is the only deadline that is true for both.
    """
    from app.services.escrow.release import (
        DEFAULT_RELEASE_AFTER_DELIVERED_HOURS,
        _read_config_int,
    )
    from app.services.returns.lane1 import REPORT_WINDOW_HOURS

    release_hours = _read_config_int(
        "release_after_delivered_hours", DEFAULT_RELEASE_AFTER_DELIVERED_HOURS
    )
    return min(REPORT_WINDOW_HOURS, release_hours)


def _delivered_at(client: Any, order_id: str) -> datetime | None:
    """First ``delivered`` audit event: the timestamp the release and report windows use."""
    rows = _rows(
        client.table("order_events")
        .select("created_at")
        .eq("order_id", order_id)
        .eq("to_status", "delivered")
        .execute()
    )
    times: list[datetime] = []
    for row in rows:
        parsed = datetime.fromisoformat(str(row.get("created_at") or "").replace("Z", "+00:00"))
        times.append(parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC))
    return min(times) if times else None


def _goods(client: Any, order_id: str) -> list[dict[str, Any]]:
    """Product lines a buyer can return: a free gift goes back with the item it came with."""
    items = _rows(
        client.table("order_items")
        .select("id, item_kind, title_snapshot, is_offer_gift")
        .eq("order_id", order_id)
        .execute()
    )
    return [
        item
        for item in items
        if item.get("item_kind") == "product" and item.get("is_offer_gift") is not True
    ]


def enqueue_delivered_email(client: Any, order_id: str) -> dict[str, Any] | None:
    """Queue the email once; ``None`` when off, not goods, or already queued.

    Raises when the facts cannot be read (the caller logs): an email without a true
    deadline is never queued.
    """
    if not order_delivered_email_enabled():
        return None
    goods = _goods(client, order_id)
    if not goods:
        return None
    orders = _rows(
        client.table("orders")
        .select("customer_id, fulfilment")
        .eq("id", order_id)
        .limit(1)
        .execute()
    )
    customer_id = orders[0].get("customer_id") if orders else None
    if not customer_id:
        return None
    delivered_at = _delivered_at(client, order_id)
    if delivered_at is None:
        raise ValueError("order has no delivered event")
    deadline = delivered_at + timedelta(hours=report_window_hours())
    order_url = order_links(order_id)["order_url"]
    return enqueue_outbox_row(
        client,
        event_type=DELIVERED_REPORT_EVENT,
        entity_id=order_id,
        channel="email",
        template=DELIVERED_REPORT_TEMPLATE,
        payload={
            "order_id": order_id,
            "order_reference": order_id.replace("-", "")[:8].upper(),
            "recipient_id": str(customer_id),
            "fulfilment": str(orders[0].get("fulfilment") or ""),
            "report_deadline": deadline.astimezone(UTC).isoformat(),
            # One link per item: the return page files against the item named in the link.
            "return_items": [
                {
                    "title": " ".join(str(item.get("title_snapshot") or "").split())[:80],
                    "url": f"{order_url}/return?item={item['id']}",
                }
                for item in goods
            ],
            "report_url": f"{order_url}#{REPORT_FORM_ANCHOR}",
        },
    )


def generic_delivered_order_id(
    dedupe_key: str, template: str | None, payload: dict[str, Any]
) -> str:
    """Order id when a row is a generic "delivered" message this email covers, else "".

    Two producers: the SLA watch (``order_delivered``) and a vendor's own status change
    (``order_status_changed`` to ``delivered``, entity id ``{order_id}:delivered``).
    """
    event_type, entity_id = split_dedupe_key(dedupe_key)
    if event_type == ORDER_DELIVERED_EVENT and template == ORDER_DELIVERED_EVENT:
        return entity_id
    if template == "order_status_changed" and payload.get("to_status") == "delivered":
        return str(payload.get("order_id") or "")
    return ""


def delivered_email_queued(client: Any, order_id: str) -> bool | None:
    """Whether this order's email above has gone, or may have gone.

    A send whose outcome is unknown (parked ``failed`` with ``delivery_unknown``) may have
    reached the buyer, so it counts: nothing else is sent by itself. One the provider refused,
    or one held back for consent, does not count. ``None`` while it is still waiting to go, or
    when the row cannot be read: the caller must not send, or close its own message, yet.
    """
    try:
        rows = _rows(
            client.table("notification_outbox")
            .select("id, template, status, payload")
            .eq("dedupe_key", build_dedupe_key(DELIVERED_REPORT_EVENT, order_id, "email"))
            .limit(1)
            .execute()
        )
    except Exception:
        logger.warning("delivered email lookup failed", exc_info=True)
        return None
    for row in rows:
        payload = row.get("payload") or {}
        if row.get("template") != DELIVERED_REPORT_TEMPLATE or payload.get("_suppressed"):
            continue
        if row.get("status") == "pending":
            return None
        if row.get("status") == "sent" or payload.get("delivery_unknown") is True:
            return True
        # Given up because the buyer's profile could not be read: nothing else is sent by
        # itself either, so the caller keeps waiting and then parks its message.
        if (
            payload.get("failure_reason") == RECIPIENT_UNREADABLE
            and order_delivered_email_enabled()
        ):
            return None
    return False


def hold_times(payload: dict[str, Any], now: datetime) -> dict[str, str]:
    """``since`` and ``seen`` for an ordinary message that is still waiting at ``now``."""
    held = payload.get(HELD_KEY)
    since = now
    if isinstance(held, dict):
        try:
            # A wait that has run out stays run out, however long since the last look.
            if (
                _nearly_ran_out(held)
                or now - datetime.fromisoformat(str(held["seen"])) <= HELD_BREAK
            ):
                since = datetime.fromisoformat(str(held["since"]))
        except (KeyError, TypeError, ValueError):
            since = now
    times = {"since": since.isoformat(), "seen": now.isoformat()}
    if isinstance(held, dict) and held.get(PARKING_MARK):
        times[PARKING_MARK] = "1"
    return times


def _waited(held: dict[str, Any]) -> timedelta:
    return datetime.fromisoformat(str(held["seen"])) - datetime.fromisoformat(str(held["since"]))


def waited_too_long(held: dict[str, str]) -> bool:
    return _waited(held) >= DELIVERED_EMAIL_MAX_WAIT


def note_overdue(held: dict[str, str]) -> bool:
    """Long past the limit: a row no longer waits for its staff entry to be written."""
    return _waited(held) >= DELIVERED_EMAIL_MAX_WAIT + NOTE_GRACE


def _nearly_ran_out(held: dict[str, Any]) -> bool:
    """A wait last saved this close to the limit may have run out unsaved: never restarted."""
    return _waited(held) >= DELIVERED_EMAIL_MAX_WAIT - NEAR_LIMIT


def _staff_note(client: Any, order_id: str, action: str, row_id: str) -> bool:
    """Put a row that needs a person where staff see it: the admin audit log."""
    try:
        client.table("audit_log").insert(
            {
                "actor": None,
                "action": action,
                "entity_type": "order",
                "entity_id": order_id,
                "before": None,
                "after": {
                    "outbox_row_id": row_id,
                    "needs_review": action != MESSAGE_NOT_NEEDED_ACTION,
                    "resend": False,
                },
            }
        ).execute()
    except Exception:
        logger.exception("delivered email audit_log write failed for outbox row %s", row_id)
        return False
    return True


def nothing_to_wait_for(client: Any, order_id: str) -> bool:
    """The email is off, the outbox says this order never had one queued, and no message of
    the order is parked or being parked.

    Such a message must not wait on an unreadable audit log.
    """
    if order_delivered_email_enabled():
        return False
    try:
        if _rows(
            client.table("notification_outbox")
            .select("id")
            .eq("dedupe_key", build_dedupe_key(DELIVERED_REPORT_EVENT, order_id, "email"))
            .limit(1)
            .execute()
        ):
            return False
        return _parked_in_outbox(client, order_id) is False
    except Exception:
        logger.warning("delivered email lookup failed", exc_info=True)
        return False


def _parked_in_outbox(client: Any, order_id: str) -> bool | None:
    """Whether the outbox itself holds a parked message of this order; ``None`` if unreadable.

    Does not need the audit log, which a row may have been parked without.
    """
    keys = [
        build_dedupe_key(event, entity, channel)
        for event, entity in (
            (ORDER_DELIVERED_EVENT, order_id),
            (STATUS_CHANGE_EVENT, f"{order_id}:delivered"),
        )
        for channel in ("whatsapp", "sms", "email")
    ]
    try:
        rows = _rows(
            client.table("notification_outbox")
            .select("status, payload")
            .in_("dedupe_key", keys)
            .execute()
        )
    except Exception:
        logger.warning("parked message lookup in the outbox failed", exc_info=True)
        return None
    return any(_is_parked_or_parking(row) for row in rows)


def _is_parked_or_parking(row: dict[str, Any]) -> bool:
    """Parked, or marked for parking and still pending because a later write failed."""
    payload = row.get("payload") or {}
    if row.get("status") == "failed":
        return bool(payload.get("failure_reason") == PARKED_REASON)
    held = payload.get(HELD_KEY)
    return (
        row.get("status") == "pending" and isinstance(held, dict) and bool(held.get(PARKING_MARK))
    )


def may_send_without_audit_log(client: Any, order_id: str) -> bool:
    """The outbox alone shows that the email did not go and nothing of the order is parked."""
    return (
        delivered_email_queued(client, order_id) is False
        and _parked_in_outbox(client, order_id) is False
    )


def message_parked(client: Any, order_id: str) -> bool | None:
    """Whether an ordinary message of this order was already parked.

    ``None`` (hold) if unreadable, except where ``nothing_to_wait_for``.
    """
    try:
        rows = _rows(
            client.table("audit_log")
            .select("after")
            .eq("entity_id", order_id)
            .eq("action", MESSAGE_PARKED_ACTION)
            .limit(1)
            .execute()
        )
    except Exception:
        logger.error("parked message lookup failed", exc_info=True)
        if nothing_to_wait_for(client, order_id):
            return False
        return None
    return True if rows else _parked_in_outbox(client, order_id)


def noted(client: Any, order_id: str, action: str, row_id: str) -> bool | None:
    """Whether this row already has this staff entry; ``None`` if unreadable."""
    try:
        rows = _rows(
            client.table("audit_log")
            .select("after")
            .eq("entity_id", order_id)
            .eq("action", action)
            .execute()
        )
    except Exception:
        logger.exception("delivered email audit_log read failed for outbox row %s", row_id)
        return None
    return any((row.get("after") or {}).get("outbox_row_id") == row_id for row in rows)


def _staff_note_once(client: Any, order_id: str, action: str, row_id: str) -> bool:
    """Safe to repeat: callers retry until it succeeds, with one note per row."""
    found = noted(client, order_id, action, row_id)
    if found is None:
        return False
    return found or _staff_note(client, order_id, action, row_id)


def record_unknown_delivery(client: Any, order_id: str, row_id: str) -> bool:
    """An uncertain send of this email."""
    return _staff_note_once(client, order_id, DELIVERY_UNKNOWN_ACTION, row_id)


def record_parked_message(client: Any, order_id: str, row_id: str) -> bool:
    """An ordinary "delivered" message that waited too long for this email."""
    return _staff_note_once(client, order_id, MESSAGE_PARKED_ACTION, row_id)


def record_parked_message_not_needed(client: Any, order_id: str, row_id: str) -> bool:
    """Correct an earlier "parked" entry once the email is known to have been sent.

    A send with an unknown outcome corrects nothing: it has its own entry for staff.
    """
    parked = noted(client, order_id, MESSAGE_PARKED_ACTION, row_id)
    if parked is None:
        return False
    if not parked:
        return True
    try:
        rows = _rows(
            client.table("notification_outbox")
            .select("status, payload")
            .eq("dedupe_key", build_dedupe_key(DELIVERED_REPORT_EVENT, order_id, "email"))
            .limit(1)
            .execute()
        )
    except Exception:
        logger.warning("delivered email lookup failed", exc_info=True)
        return False
    if not any(
        row.get("status") == "sent" and not (row.get("payload") or {}).get("_suppressed")
        for row in rows
    ):
        return True
    return _staff_note_once(client, order_id, MESSAGE_NOT_NEEDED_ACTION, row_id)
