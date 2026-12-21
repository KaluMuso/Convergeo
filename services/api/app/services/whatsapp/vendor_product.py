"""Add a draft listing from WhatsApp. Flag ``wa_vendor_add_product``, default off.

The draft is not buyable. The vendor approves the category and photos in the app.
A photo on the message is recorded by its WhatsApp media id; it is not downloaded.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.errors import AppError
from app.routers.vendor_listings import ListingCreateRequest, create_listing_for_vendor
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.flags import WA_VENDOR_ADD_PRODUCT, flag_enabled
from app.services.whatsapp.identity import resolve_vendor_owner
from app.services.whatsapp.reply import queue_session_reply

logger = logging.getLogger(__name__)

_ADD = re.compile(r"^(?:add\s+)?(.+?)\s+(\d+(?:\.\d{1,2})?)$", re.IGNORECASE)
_MAX_NGWEE = 10_000_000


class _Service:
    def __init__(self, client: Any) -> None:
        self.client = client


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _kwacha_to_ngwee(token: str) -> int | None:
    try:
        major = Decimal(token)
    except InvalidOperation:
        return None
    if major <= 0:
        return None
    ngwee = int((major * 100).to_integral_value())
    if ngwee <= 0 or ngwee > _MAX_NGWEE:
        return None
    return ngwee


def _placeholder_category(client: Any) -> str | None:
    response = (
        client.table("categories")
        .select("id, prohibited, status")
        .eq("prohibited", False)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    if not rows or not rows[0].get("id"):
        return None
    return str(rows[0]["id"])


def handle_add_product(
    client: Any,
    *,
    phone: str,
    text: str,
    inbound_message_id: str | None,
    photo_id: str | None = None,
) -> bool:
    stripped = text.strip()
    if not stripped.lower().startswith("add ") and not photo_id:
        return False
    if not flag_enabled(client, WA_VENDOR_ADD_PRODUCT):
        return False
    if not whatsapp_recipient_allowed(phone):
        return False
    vendor = resolve_vendor_owner(client, phone)
    if vendor is None:
        return False

    match = _ADD.match(stripped)
    if match is None:
        queue_session_reply(
            client,
            to_phone=phone,
            body="Send: add Product name 85.00",
            inbound_message_id=inbound_message_id,
        )
        return True
    name = match.group(1).strip()
    ngwee = _kwacha_to_ngwee(match.group(2))
    if len(name) < 2 or ngwee is None:
        queue_session_reply(
            client,
            to_phone=phone,
            body="Send: add Product name 85.00",
            inbound_message_id=inbound_message_id,
        )
        return True

    category_id = _placeholder_category(client)
    if category_id is None:
        queue_session_reply(
            client,
            to_phone=phone,
            body="Add this product in the app so you can pick a category.",
            inbound_message_id=inbound_message_id,
        )
        return True

    description = f"Added on WhatsApp. {name}. Approve it in the app before it goes live."
    if photo_id:
        description = f"{description} WhatsApp photo {photo_id}."
    try:
        body = ListingCreateRequest(
            mode="quick_list",
            title_override=name[:120],
            price_ngwee=ngwee,
            product_class="D",
            condition="new",
            stock_mode="tracked",
            stock_qty=0,
            category_id=category_id,
            description=description,
            publish=False,
        )
        create_listing_for_vendor(_Service(client), vendor=vendor, body=body)
    except AppError as exc:
        logger.info("whatsapp.add_product_refused", extra={"code": exc.code})
        queue_session_reply(
            client,
            to_phone=phone,
            body="That product could not be saved as a draft. Add it in the app.",
            inbound_message_id=inbound_message_id,
        )
        return True

    queue_session_reply(
        client,
        to_phone=phone,
        body=(
            f"Draft saved: {name}. It is not for sale yet. "
            "Open the app to check the category and approve it."
        ),
        inbound_message_id=inbound_message_id,
    )
    return True
