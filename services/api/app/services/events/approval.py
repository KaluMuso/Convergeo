"""Admin approval before an event goes live (King, 25 Dec 2026).

While ``event_approval_required`` is on, publishing puts an event in the admin queue: it
stays a draft until an admin approves it or sends it back with a reason. Changing the
date, place or price of a live event takes it off sale until it is approved again.
Tickets already sold stay valid throughout, as for any unpublished event.

Only an explicit OFF lets organisers publish by themselves; a missing row or a failed
read still asks for approval.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Final, Literal, cast

from app.services.kyc.state_machine import ServiceRoleClient

logger = logging.getLogger(__name__)

APPROVAL_REQUIRED_FLAG: Final = "event_approval_required"
TABLE: Final = "event_approvals"

ApprovalState = Literal["pending", "approved", "changes_requested"]

_PLACE = ("venue", "landmark", "city", "lat", "lng")
_SHOWN = (
    "title",
    "description",
    "images",
    "category_slug",
    "event_type",
    "visibility",
    "recurrence_rule",
    "age_restriction",
    "terms",
    "archetype",
    "archetype_details",
    "platform_fee_payer",
    "refund_policy_key",
)
_EVENT_COLUMNS = ", ".join(("id", "status", "slug", "organiser_vendor_id", *_PLACE, *_SHOWN))
_TYPE_COLUMNS = (
    "id, event_id, name, kind, price_ngwee, qty_cap, perks, "
    "early_bird_price_ngwee, early_bird_until"
)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return [data]
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def approval_required(service_client: ServiceRoleClient) -> bool:
    try:
        rows = _rows(
            service_client.client.table("feature_flags")
            .select("enabled")
            .eq("flag", APPROVAL_REQUIRED_FLAG)
            .execute()
        )
    except Exception:
        logger.warning("event approval flag read failed; approval still required")
        return True
    return not (rows and rows[0].get("enabled") is False)


def load_approvals(client: Any, event_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not event_ids:
        return {}
    rows = _rows(
        client.table(TABLE)
        .select("event_id, state, submitted_at, was_live, reason")
        .in_("event_id", event_ids)
        .execute()
    )
    return {str(row["event_id"]): row for row in rows}


def approvals_to_show(client: Any, event_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Approval notes for an organiser's page, which must still open when they can't be read."""
    try:
        return load_approvals(client, event_ids)
    except Exception:
        logger.warning("event approvals could not be read; showing events without them")
        return {}


def _persist[T](step: Callable[[], T]) -> T:
    """Holding an event back must not be lost to one dropped connection."""
    for _ in range(2):
        try:
            return step()
        except Exception:
            logger.warning("event approval step failed; trying again", exc_info=True)
    return step()


def submit_for_approval(client: Any, event_id: str, *, was_live: bool = False) -> None:
    client.table(TABLE).upsert(
        {
            "event_id": event_id,
            "state": "pending",
            "submitted_at": datetime.now(UTC).isoformat(),
            "was_live": was_live,
            "decided_at": None,
            "decided_by": None,
            "reason": None,
        },
        on_conflict="event_id",
    ).execute()


def record_decision(
    client: Any,
    event_id: str,
    *,
    state: Literal["approved", "changes_requested"],
    actor_id: str,
    reason: str | None = None,
) -> bool:
    """Decide a waiting event. False when it is not waiting any more."""
    return bool(
        _rows(
            client.table(TABLE)
            .update(
                {
                    "state": state,
                    "decided_at": datetime.now(UTC).isoformat(),
                    "decided_by": actor_id,
                    "reason": reason,
                }
            )
            .eq("event_id", event_id)
            .eq("state", "pending")
            .execute()
        )
    )


def load_event_content(client: Any, event_id: str) -> dict[str, Any] | None:
    """Everything an admin approves: the event, its dates and its prices."""
    events = _rows(client.table("events").select(_EVENT_COLUMNS).eq("id", event_id).execute())
    if not events:
        return None
    instances = _rows(
        client.table("event_instances")
        .select("id, starts_at, ends_at, capacity")
        .eq("event_id", event_id)
        .order("starts_at")
        .order("id")
        .execute()
    )
    types = _rows(
        client.table("ticket_types")
        .select(_TYPE_COLUMNS)
        .eq("event_id", event_id)
        .order("id")
        .execute()
    )
    tiers = (
        _rows(
            client.table("ticket_type_price_tiers")
            .select("ticket_type_id, min_qty, price_ngwee")
            .in_("ticket_type_id", [str(row["id"]) for row in types])
            .order("ticket_type_id")
            .order("min_qty")
            .execute()
        )
        if types
        else []
    )
    return {"event": events[0], "instances": instances, "ticket_types": types, "tiers": tiers}


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _date_place_price(content: dict[str, Any]) -> dict[str, Any]:
    return {
        "place": {key: content["event"].get(key) for key in _PLACE},
        "dates": [
            [row.get("id"), row.get("starts_at"), row.get("ends_at")]
            for row in content["instances"]
        ],
        "prices": [
            [
                row.get("id"),
                row.get("kind"),
                row.get("price_ngwee"),
                row.get("early_bird_price_ngwee"),
                row.get("early_bird_until"),
            ]
            for row in content["ticket_types"]
        ],
        "tiers": [
            [row.get("ticket_type_id"), row.get("min_qty"), row.get("price_ngwee")]
            for row in content["tiers"]
        ],
    }


def review_version(content: dict[str, Any]) -> str:
    """Fingerprint of what the admin was shown; a decision applies only to that."""
    return _digest(
        {
            "shown": {key: content["event"].get(key) for key in _SHOWN},
            "core": _date_place_price(content),
            "capacity": [[row.get("id"), row.get("capacity")] for row in content["instances"]],
            "types": [
                [row.get("id"), row.get("name"), row.get("qty_cap"), row.get("perks")]
                for row in content["ticket_types"]
            ],
        }
    )


def take_off_sale_for_approval(client: Any, event_id: str, *, was_live: bool = True) -> None:
    """Put a live event back in the queue. Queued first, so it is never hidden and forgotten."""
    try:
        _persist(lambda: submit_for_approval(client, event_id, was_live=was_live))
    finally:
        # Hidden even if queueing failed: the organiser can then ask for approval themselves.
        _persist(
            lambda: (
                client.table("events")
                .update({"status": "draft"})
                .eq("id", event_id)
                .eq("status", "published")
                .execute()
            )
        )


class EventChange:
    """What :func:`watch_event_change` found once the change was written."""

    needs_approval_again: bool = False


@contextmanager
def watch_event_change(service_client: ServiceRoleClient, event_id: str) -> Iterator[EventChange]:
    """Wrap a write to an event, its dates or its prices.

    If the date, place or price is different afterwards and the event is live, it goes back
    to the queue. That also covers a write that failed half way, and an approval that landed
    while the write was running.
    """
    change = EventChange()
    if not approval_required(service_client):
        yield change
        return
    client = service_client.client
    before = load_event_content(client, event_id)
    try:
        yield change
    finally:
        try:
            after = _persist(lambda: load_event_content(client, event_id))
        except Exception:
            # Can't tell what changed, so nobody buys until an admin has looked.
            if before is not None and before["event"].get("status") == "published":
                take_off_sale_for_approval(client, event_id)
            raise
        if (
            before is not None
            and after is not None
            and after["event"].get("status") == "published"
            and _date_place_price(before) != _date_place_price(after)
        ):
            take_off_sale_for_approval(client, event_id)
            change.needs_approval_again = True


def approval_view(row: dict[str, Any] | None, status: str) -> tuple[ApprovalState | None, str]:
    """(state, reason) to show the organiser; an approval that was used up shows nothing."""
    if row is None or status != "draft" or row.get("state") == "approved":
        return None, ""
    return cast(ApprovalState, row["state"]), str(row.get("reason") or "")
