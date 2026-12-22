"""Outbox entity id for a chat reply."""

from __future__ import annotations

from uuid import uuid4


def dedupe_log_fields(dedupe_key: str | None) -> dict[str, str | None]:
    """Loggable parts of an outbox key: the event type and the entity's last 6 chars.

    The middle can be an inbound WhatsApp message id, which encodes a phone number.
    """
    parts = (dedupe_key or "").split(":")
    middle = ":".join(parts[1:-1])
    return {"dedupe_event_type": parts[0] or None, "dedupe_entity_tail": middle[-6:] or None}


def session_reply_entity_id(inbound_message_id: str | None) -> str:
    """One reply per inbound message. Never built from the phone or the text.

    Without an inbound id the reply gets a fresh id, so two equal replies are both
    sent and no phone number ends up in a dedupe key.
    """
    return inbound_message_id or f"wa-reply:{uuid4().hex}"
