"""Dispatch inbound vendor WhatsApp messages. Each lane checks its own flag."""

from __future__ import annotations

import logging
from typing import Any

from app.services.whatsapp.confirmations import handle_confirmation
from app.services.whatsapp.flags import VENDOR_FLAGS, flag_enabled
from app.services.whatsapp.guard import admit_vendor_message
from app.services.whatsapp.vendor_menu import handle_vendor_menu
from app.services.whatsapp.vendor_product import handle_add_product
from app.services.whatsapp.vendor_shop import handle_vendor_shop
from app.services.whatsapp.vendor_stock import handle_vendor_stock

logger = logging.getLogger(__name__)


def handle_vendor_whatsapp(client: Any, *, phone: str, message: dict[str, Any]) -> bool:
    """True when a vendor lane handled the message. Never raises into the webhook."""
    try:
        text_node = message.get("text")
        body = text_node.get("body") if isinstance(text_node, dict) else None
        text = body if isinstance(body, str) else ""
        message_id = message.get("id")
        inbound_id = message_id if isinstance(message_id, str) else None
        # With every lane off, nothing is read or counted.
        if not any(flag_enabled(client, flag) for flag in VENDOR_FLAGS):
            return False
        vendor = admit_vendor_message(client, phone=phone, message=message)
        if vendor is None:
            return False
        if handle_confirmation(
            client,
            vendor=vendor,
            phone=phone,
            text=text,
            inbound_message_id=inbound_id,
        ):
            return True
        if handle_vendor_menu(
            client,
            phone=phone,
            text=text,
            inbound_message_id=inbound_id,
        ):
            return True
        image = message.get("image")
        photo_id = None
        caption = ""
        if isinstance(image, dict):
            raw_id = image.get("id")
            photo_id = raw_id if isinstance(raw_id, str) else None
            raw_caption = image.get("caption")
            caption = raw_caption if isinstance(raw_caption, str) else ""
        add_text = caption.strip() or text
        if handle_add_product(
            client,
            phone=phone,
            text=add_text,
            inbound_message_id=inbound_id,
            photo_id=photo_id,
        ):
            return True
        if handle_vendor_shop(
            client,
            phone=phone,
            text=text,
            inbound_message_id=inbound_id,
        ):
            return True
        return handle_vendor_stock(
            client,
            phone=phone,
            text=text,
            inbound_message_id=inbound_id,
        )
    except Exception as exc:
        # Type only: a database error can quote the whole row, phone and message id included.
        logger.warning("whatsapp.vendor_inbound_failed", extra={"error_type": type(exc).__name__})
        return False
