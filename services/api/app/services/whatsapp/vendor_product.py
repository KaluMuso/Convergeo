"""Add a draft listing from WhatsApp. Flag ``wa_vendor_add_product``, default off.

The draft is not buyable. The vendor approves the category and adds photos in the
app; a photo sent in chat is not downloaded. The listing id comes from the inbound
message id, so a repeated Meta delivery cannot create a second draft.
"""

from __future__ import annotations

import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from app.errors import AppError
from app.routers.vendor_listings import ListingCreateRequest, create_listing_for_vendor
from app.services.kyc.caps import enforce_listing_cap, load_vendor_cap_limits_by_id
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


def _shop_category(client: Any, vendor_id: str) -> str | None:
    """The category of the shop's newest listing that may still be sold in.

    Category drives commission, so there is no arbitrary default: a shop with
    nothing listed yet picks one in the app.
    """
    listings = _rows(
        client.table("vendor_listings")
        .select("category_id, products(category_id)")
        .eq("vendor_id", vendor_id)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    for listing in listings:
        product = listing.get("products")
        category_id = listing.get("category_id") or (
            product.get("category_id") if isinstance(product, dict) else None
        )
        if not category_id:
            continue
        rows = _rows(
            client.table("categories")
            .select("id, show_in_vendor")
            .eq("id", category_id)
            .eq("prohibited", False)
            .eq("status", "published")
            .limit(1)
            .execute()
        )
        if rows and rows[0].get("show_in_vendor") is not False:
            return str(category_id)
    return None


def _draft_exists(client: Any, listing_id: str) -> bool:
    return bool(
        _rows(client.table("vendor_listings").select("id").eq("id", listing_id).limit(1).execute())
    )


def _listing_id(inbound_message_id: str | None) -> str:
    if not inbound_message_id:
        return str(uuid4())
    return str(uuid5(NAMESPACE_URL, f"whatsapp-add:{inbound_message_id}"))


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
            vendor_id=vendor["vendor_id"],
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
            vendor_id=vendor["vendor_id"],
            to_phone=phone,
            body="Send: add Product name 85.00",
            inbound_message_id=inbound_message_id,
        )
        return True

    def reply(body: str) -> bool:
        queue_session_reply(
            client,
            vendor_id=vendor["vendor_id"],
            to_phone=phone,
            body=body,
            inbound_message_id=inbound_message_id,
        )
        return True

    saved = (
        f"Draft saved: {name}. It is not for sale yet. "
        "Open the app to check the category, add photos and approve it."
    )
    listing_id = _listing_id(inbound_message_id)
    if _draft_exists(client, listing_id):
        return reply(saved)

    category_id = _shop_category(client, vendor["vendor_id"])
    if category_id is None:
        return reply("Add this product in the app so you can pick a category.")

    def insert_once(payload: dict[str, Any]) -> dict[str, Any]:
        rows = _rows(
            client.table("vendor_listings").insert({**payload, "id": listing_id}).execute()
        )
        return rows[0]

    service = _Service(client)
    try:
        enforce_listing_cap(load_vendor_cap_limits_by_id(service, vendor["vendor_id"]))
        body = ListingCreateRequest(
            mode="quick_list",
            title_override=name[:120],
            price_ngwee=ngwee,
            product_class="D",
            condition="new",
            stock_mode="tracked",
            stock_qty=0,
            category_id=category_id,
            # Buyers can see this after publishing: no internal notes or media ids.
            description=f"{name[:120]}, sold by this shop.",
            publish=False,
        )
        create_listing_for_vendor(
            service,
            vendor={"id": vendor["vendor_id"], "owner_user_id": vendor["owner_user_id"]},
            body=body,
            insert_listing=insert_once,
        )
    except AppError as exc:
        logger.info("whatsapp.add_product_refused", extra={"code": exc.code})
        if exc.code == "listing_cap_exceeded":
            return reply("Your shop is at its listing limit. Remove one in the app first.")
        return reply("That product could not be saved as a draft. Add it in the app.")

    return reply(saved)
