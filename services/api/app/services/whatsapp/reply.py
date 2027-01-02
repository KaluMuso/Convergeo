"""Queue a WhatsApp session reply. The Cloud API adapter sends it as text.

Session replies are only delivered when the production send switch and the
allowlist both allow the number. A duplicate inbound id does not queue twice.
"""

from __future__ import annotations

from typing import Any

from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.bindings import resolve_bound_vendor
from app.services.whatsapp.dedupe_key import session_reply_entity_id

SESSION_TEMPLATE = "wa_session_text"


def session_allowed(client: Any, payload: dict[str, Any]) -> bool:
    """Recheck STOP and shop ownership after the reply has waited in the outbox."""
    phone = payload.get("to")
    if not isinstance(phone, str) or not whatsapp_recipient_allowed(phone):
        return False
    vendor = resolve_bound_vendor(client, phone)
    return vendor is not None and vendor["vendor_id"] == payload.get("vendor_id")


def queue_session_reply(
    client: Any,
    *,
    vendor_id: str,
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
            "vendor_id": vendor_id,
            "whatsapp_only": True,
            "to": to_phone,
            "body": text[:1000],
        },
    )
