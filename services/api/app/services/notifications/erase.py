"""Clear personal data from notifications: on account deletion, and once they are old.

A ``notification_outbox`` row can hold the person's phone number or email, the text sent
to them, and a WhatsApp message id, which encodes the number. The row itself stays, with
its template, channel and result, because reports count them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.notifications.dedupe import split_dedupe_key
from app.services.notifications.inventory import BY_TEMPLATE, RECIPIENT_KEYS

OUTBOX_TABLE = "notification_outbox"
ERASED_KEY = "erased"
# Case records for staff about the person's order, in the person's own words. Nothing else
# keeps them and the case may still be open, so they stay.
STAFF_RECORDS = frozenset({"order-support-request", "lane1-return-intent"})
# Messages to somebody else that repeat details the person entered: a gift recipient's
# number and name, the delivery address given to a courier, or the text of a job request.
DETAIL_TEMPLATES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("orders", "order_id", ("gift_ready_pickup", "courier_dispatch_request")),
    ("jobs", "job_id", ("rfq_job_broadcast",)),
    ("checkout_groups", "checkout_group_id", ("gift_recipient_notice",)),
)

FEEDBACK_TEMPLATE = "beta_feedback"

# Same time as the WhatsApp messages customers send us (docs/ops/data-retention.md).
RETENTION_DAYS = 90
# Conversations with a customer that staff can reopen, and feedback, whose only copy is here.
# How long to keep them is not decided yet.
KEPT_WHEN_OLD = STAFF_RECORDS | {"admin-support-reply", FEEDBACK_TEMPLATE}
_OLD_ROWS_PER_RUN = 500

_BATCH = 500
_ID_BATCH = 100
_PHONE_KEYS = ("to", "phone", "phone_e164")
# How the send ended. These say nothing about the person.
_KEPT_KEYS = ("_suppressed", "suppression_reason", "delivery_unknown")


def _payload(row: dict[str, Any]) -> dict[str, Any]:
    payload = row.get("payload")
    return payload if isinstance(payload, dict) else {}


def _addressed_user(row: dict[str, Any]) -> str | None:
    """The user this row was sent to, or None when it names nobody (only a number)."""
    payload = _payload(row)
    for key in RECIPIENT_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    entry = BY_TEMPLATE.get(str(row.get("template") or ""))
    if entry is not None and entry.audience in ("vendor", "auto") and payload.get("vendor_id"):
        return f"vendor:{payload['vendor_id']}"
    customer = payload.get("customer_id")
    return customer if isinstance(customer, str) and customer else None


def _safe_dedupe_key(row: dict[str, Any], digits: str) -> str:
    """Keep the key, which stops a second send, unless it holds a number or an address."""
    key = str(row.get("dedupe_key") or "")
    if "wamid" not in key and "@" not in key and not (digits and digits in key):
        return key
    event_type, _entity = split_dedupe_key(key)
    return f"{event_type}:erased-{row['id']}:{row.get('channel')}"


def _pages(query: Callable[[str | None], Any]) -> Iterator[list[dict[str, Any]]]:
    """``query(after_id)`` builds one page, ordered by id, of rows not erased yet."""
    after: str | None = None
    while True:
        found = [row for row in query(after).execute().data or [] if isinstance(row, dict)]
        if not found:
            return
        yield found
        after = str(found[-1]["id"])


def _erase(client: Any, row: dict[str, Any], digits: str) -> None:
    payload = _payload(row)
    changes: dict[str, Any] = {
        "payload": {ERASED_KEY: True, **{k: payload[k] for k in _KEPT_KEYS if k in payload}},
        "dedupe_key": _safe_dedupe_key(row, digits),
    }
    if row.get("status") == "pending":
        # The account is gone, so there is nobody left to send this to. A dispatcher that
        # holds this row can no longer write the old details back to it.
        cancel = {**changes, "status": "failed", "next_retry_at": None}
        waiting = client.table(OUTBOX_TABLE).update(cancel).eq("id", row["id"])
        if waiting.eq("status", "pending").execute().data:
            return
        # It was sent, or failed, since we read it. That result stays.
        now = (
            client.table(OUTBOX_TABLE).select("status, payload").eq("id", row["id"]).execute().data
        )
        if now and now[0].get("status") != "pending":
            _erase(client, {**row, **now[0]}, digits)
        return
    client.table(OUTBOX_TABLE).update(changes).eq("id", row["id"]).execute()


def erase_outbox_for_account(
    client: Any,
    *,
    user_id: str,
    phone: str | None,
    phone_confirmed: bool,
) -> None:
    """On account deletion: clear every notification sent to this person.

    Covers rows that name the account, rows that hold only the phone number, and finished
    messages to others that repeat details the person entered. A row addressed to another account
    is left alone even if it shares the number, because a profile's number is not proof of
    ownership. For the same reason a waiting message that holds only the number is cancelled
    only when the number was confirmed. Running it twice changes nothing.
    """
    digits = re.sub(r"\D", "", phone or "")

    def pages(contains: dict[str, str]) -> Iterator[list[dict[str, Any]]]:
        def query(after: str | None) -> Any:
            built = _open_rows(client).contains("payload", contains)
            return _page(built, after)

        return _pages(query)

    for key in (*RECIPIENT_KEYS, "customer_id"):
        for page in pages({key: user_id}):
            for row in page:
                if row.get("template") not in STAFF_RECORDS and _addressed_user(row) == user_id:
                    _erase(client, row, digits)

    for number in (f"+{digits}", digits) if digits else ():
        for key in _PHONE_KEYS:
            for page in pages({key: number}):
                for row in page:
                    if _addressed_user(row) is not None:
                        continue
                    if row.get("status") != "pending" or phone_confirmed:
                        _erase(client, row, digits)

    for page in pages({"user_id": user_id}):
        for row in page:
            if row.get("template") == FEEDBACK_TEMPLATE and row.get("status") != "pending":
                _erase(client, row, digits)

    for table, key, templates in DETAIL_TEMPLATES:
        # In pages too: one answer never holds more than the database's row limit.
        for owned in _pages(_owned(client, table, user_id)):
            for page in _pages(_details(client, key, templates, [str(row["id"]) for row in owned])):
                for row in page:
                    _erase(client, row, digits)


def clear_old_outbox_details(
    client: Any,
    *,
    now: datetime | None = None,
    retention_days: int = RETENTION_DAYS,
) -> int:
    """Clear the details of notifications that finished more than ``retention_days`` ago.

    Returns how many were cleared. One run stops at ``_OLD_ROWS_PER_RUN``; the next one goes on.
    A notification still waiting to go out is never touched, however old it is.
    """
    cutoff = ((now or datetime.now(UTC)) - timedelta(days=retention_days)).isoformat()

    def query(after: str | None) -> Any:
        # A plain "not in" would also drop rows without a template.
        others = f"template.is.null,template.not.in.({','.join(sorted(KEPT_WHEN_OLD))})"
        built = _open_rows(client).neq("status", "pending").lt("updated_at", cutoff).or_(others)
        return _page(built, after)

    cleared = 0
    for page in _pages(query):
        for row in page:
            payload = _payload(row)
            number = next((str(payload[key]) for key in _PHONE_KEYS if payload.get(key)), "")
            _erase(client, row, re.sub(r"\D", "", number))
            cleared += 1
        if cleared >= _OLD_ROWS_PER_RUN:
            break
    return cleared


def _owned(client: Any, table: str, user_id: str) -> Callable[[str | None], Any]:
    def query(after: str | None) -> Any:
        built = client.table(table).select("id").eq("customer_id", user_id)
        return _page(built, after, size=_ID_BATCH)

    return query


def _details(
    client: Any, key: str, templates: tuple[str, ...], ids: list[str]
) -> Callable[[str | None], Any]:
    def query(after: str | None) -> Any:
        # One still waiting to go out is for someone else, so it is not cancelled.
        built = (
            _open_rows(client)
            .in_("template", list(templates))
            .in_(f"payload->>{key}", ids)
            .neq("status", "pending")
        )
        return _page(built, after)

    return query


def _open_rows(client: Any) -> Any:
    return (
        client.table(OUTBOX_TABLE)
        .select("id, dedupe_key, channel, template, status, payload")
        .not_.contains("payload", {ERASED_KEY: True})
    )


def _page(query: Any, after: str | None, *, size: int | None = None) -> Any:
    if after is not None:
        query = query.gt("id", after)
    return query.order("id").limit(size or _BATCH)
