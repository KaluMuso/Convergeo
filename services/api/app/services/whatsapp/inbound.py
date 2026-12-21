"""Dispatch inbound vendor WhatsApp messages. Each lane checks its own flag."""

from __future__ import annotations

import logging
from typing import Any

from app.services.whatsapp.vendor_menu import handle_vendor_menu

logger = logging.getLogger(__name__)


def handle_vendor_whatsapp(client: Any, *, phone: str, message: dict[str, Any]) -> bool:
    """True when a vendor lane handled the message. Never raises into the webhook."""
    try:
        text_node = message.get("text")
        body = text_node.get("body") if isinstance(text_node, dict) else None
        text = body if isinstance(body, str) else ""
        message_id = message.get("id")
        inbound_id = message_id if isinstance(message_id, str) else None
        return handle_vendor_menu(
            client,
            phone=phone,
            text=text,
            inbound_message_id=inbound_id,
        )
    except Exception:
        logger.warning("whatsapp.vendor_inbound_failed", exc_info=True)
        return False
