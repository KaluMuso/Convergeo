"""One claim rule for webhook receivers that do their work inside the request.

The claim row in ``webhook_events`` stops a replay from doing the work twice. It
must not also stop the provider's retry when the first try broke half-way. So a
claim has two steps: :func:`claim_webhook_event` before the work and
:func:`finish_webhook_event` after it. A claimed event that never finished may
run again, which means the caller's work has to be safe to repeat.

Lenco does not use this: ``webhooks_lenco`` only stores the event, and
``drain_pending_webhook_events`` does the work and retries it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

from app.services.db_chunk import fetch_all_rows

WEBHOOK_EVENTS_TABLE: Final = "webhook_events"


def claim_webhook_event(
    client: Any, *, provider: str, event_id: str, raw: dict[str, Any] | None = None
) -> bool:
    """Return True when the caller should do the work, False when it is already done.

    Raises the database error when the claim could not be stored and no earlier
    claim exists. The provider then gets a 5xx and sends the event again; a 200
    here would lose it.

    Pass ``raw`` when the work can also be finished without the provider: it is stored
    with the claim, and ``unfinished_webhook_events`` gives it back.
    """
    claim: dict[str, Any] = {"provider": provider, "event_id": event_id}
    if raw is not None:
        claim["raw"] = raw
    try:
        client.table(WEBHOOK_EVENTS_TABLE).insert(claim).execute()
        return True
    except Exception:
        response = (
            client.table(WEBHOOK_EVENTS_TABLE)
            .select("id, processed_at")
            .eq("provider", provider)
            .eq("event_id", event_id)
            .maybe_single()
            .execute()
        )
        row = getattr(response, "data", None)
        if not isinstance(row, dict):
            raise
        return row.get("processed_at") is None


def unfinished_webhook_events(
    client: Any, *, provider: str, claimed_before: datetime
) -> list[dict[str, Any]]:
    """Claims whose work never finished and that were stored with ``raw``."""
    rows = fetch_all_rows(
        lambda: (
            client.table(WEBHOOK_EVENTS_TABLE)
            .select("id, event_id, raw")
            .eq("provider", provider)
            .is_("processed_at", "null")
            .lt("created_at", claimed_before.isoformat())
        )
    )
    # Claims from before ``raw`` was stored are empty: there is nothing to repeat.
    return [row for row in rows if isinstance(row.get("raw"), dict) and row["raw"]]


def finish_webhook_event(client: Any, *, provider: str, event_id: str) -> None:
    """Record that the work for this event is complete, and drop what was stored for it."""
    (
        client.table(WEBHOOK_EVENTS_TABLE)
        .update({"processed_at": datetime.now(UTC).isoformat(), "raw": {}})
        .eq("provider", provider)
        .eq("event_id", event_id)
        .execute()
    )
