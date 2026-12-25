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

WEBHOOK_EVENTS_TABLE: Final = "webhook_events"


def claim_webhook_event(client: Any, *, provider: str, event_id: str) -> bool:
    """Return True when the caller should do the work, False when it is already done.

    Raises the database error when the claim could not be stored and no earlier
    claim exists. The provider then gets a 5xx and sends the event again; a 200
    here would lose it.
    """
    try:
        client.table(WEBHOOK_EVENTS_TABLE).insert(
            {"provider": provider, "event_id": event_id}
        ).execute()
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


def finish_webhook_event(client: Any, *, provider: str, event_id: str) -> None:
    """Record that the work for this event is complete."""
    (
        client.table(WEBHOOK_EVENTS_TABLE)
        .update({"processed_at": datetime.now(UTC).isoformat()})
        .eq("provider", provider)
        .eq("event_id", event_id)
        .execute()
    )
