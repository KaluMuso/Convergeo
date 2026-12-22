"""Queue a WhatsApp session reply. The Cloud API adapter sends it as text.

Session replies are only delivered when the production send switch and the
allowlist both allow the number. A duplicate inbound id does not queue twice.
"""

from __future__ import annotations

from typing import Any

from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.whatsapp.dedupe_key import session_reply_entity_id

SESSION_TEMPLATE = "wa_session_text"


def queue_session_reply(
    client: Any,
    *,
    to_phone: str,
    body: str,
    inbound_message_id: str | None,
) -> None:
    text = body.strip()
    if not text:
        return
    enqueue_outbox_row(
        client,
        event_type="wa_vendor_session",
        entity_id=session_reply_entity_id(inbound_message_id),
        channel="whatsapp",
        template=SESSION_TEMPLATE,
        payload={
            "kind": "session",
            "to": to_phone,
            "body": text[:1000],
        },
    )
