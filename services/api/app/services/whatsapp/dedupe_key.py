"""Outbox entity id for a chat reply."""

from __future__ import annotations

from uuid import uuid4


def session_reply_entity_id(inbound_message_id: str | None) -> str:
    """One reply per inbound message. Never built from the phone or the text.

    Without an inbound id the reply gets a fresh id, so two equal replies are both
    sent and no phone number ends up in a dedupe key.
    """
    return inbound_message_id or f"wa-reply:{uuid4().hex}"
