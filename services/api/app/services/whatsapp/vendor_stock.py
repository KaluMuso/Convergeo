"""Plus and minus stock on WhatsApp. Flag ``wa_vendor_stock``, default off.

Uses the existing stock adjustment RPC. It does not rewrite the quantity
and it does not touch reservations. The vendor confirms first, and the
operation id comes from the confirmed action, so it changes the stock once.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from app.errors import AppError
from app.services.inventory.adjustment import adjust_stock
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.confirmations import SWITCHED_OFF, ask
from app.services.whatsapp.flags import WA_VENDOR_STOCK, flag_enabled
from app.services.whatsapp.identity import resolve_vendor_owner
from app.services.whatsapp.reply import queue_session_reply

logger = logging.getLogger(__name__)

_STOCK = re.compile(r"^stock\s+(.+?)\s+([+-]\d+)$", re.IGNORECASE)
_MAX_DELTA = 1000
_EDITABLE = {"draft", "active"}


class _Service:
    def __init__(self, client: Any) -> None:
        self.client = client


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _title(row: dict[str, Any]) -> str:
    """The shop's own title, else the catalogue product's name."""
    product = row.get("products")
    name = product.get("name") if isinstance(product, dict) else None
    return str(row.get("title_override") or name or "")


def _editable_listings(client: Any, vendor_id: str) -> list[dict[str, Any]]:
    rows = _rows(
        client.table("vendor_listings")
        .select("id, title_override, vendor_id, status, sale_unit, unit_step_milli, products(name)")
        .eq("vendor_id", vendor_id)
        .order("created_at")
        .limit(1000)
        .execute()
    )
    return [row for row in rows if str(row.get("status") or "") in _EDITABLE]


def _match_listings(client: Any, vendor_id: str, name: str) -> list[dict[str, Any]]:
    needle = name.casefold()
    matches = [
        row for row in _editable_listings(client, vendor_id) if needle in _title(row).casefold()
    ]
    # "Copy paper" must pick itself over "Copy paper A3".
    exact = [row for row in matches if _title(row).casefold() == needle]
    return exact or matches


def _signed(delta: int) -> str:
    return f"+{delta}" if delta > 0 else str(delta)


def handle_vendor_stock(
    client: Any,
    *,
    phone: str,
    text: str,
    inbound_message_id: str | None,
) -> bool:
    if not text.strip().lower().startswith("stock "):
        return False
    if not flag_enabled(client, WA_VENDOR_STOCK):
        return False
    if not whatsapp_recipient_allowed(phone):
        return False
    vendor = resolve_vendor_owner(client, phone)
    if vendor is None:
        return False

    match = _STOCK.match(text.strip())
    if match is None:
        queue_session_reply(
            client,
            vendor_id=vendor["vendor_id"],
            to_phone=phone,
            body="Send: stock Product name +1",
            inbound_message_id=inbound_message_id,
        )
        return True
    name = match.group(1).strip()
    delta = int(match.group(2))
    if delta == 0 or abs(delta) > _MAX_DELTA or len(name) < 2:
        queue_session_reply(
            client,
            vendor_id=vendor["vendor_id"],
            to_phone=phone,
            body="Send: stock Product name +1",
            inbound_message_id=inbound_message_id,
        )
        return True

    matches = _match_listings(client, vendor["vendor_id"], name)
    if len(matches) != 1 or not matches[0].get("id"):
        queue_session_reply(
            client,
            vendor_id=vendor["vendor_id"],
            to_phone=phone,
            body="Name one of your products, for example: stock Copy paper +1",
            inbound_message_id=inbound_message_id,
        )
        return True
    listing = matches[0]
    ask(
        client,
        vendor=vendor,
        phone=phone,
        action="stock",
        params={"listing_id": str(listing["id"]), "delta": delta},
        question=f"Change stock {_signed(delta)} on {_title(listing)}?",
        inbound_message_id=inbound_message_id,
    )
    return True


def run_stock_action(
    client: Any, *, vendor: dict[str, str], params: dict[str, Any], pending_id: str
) -> str:
    """Apply a confirmed stock change to a listing the shop still owns."""
    if not flag_enabled(client, WA_VENDOR_STOCK):
        return SWITCHED_OFF
    listing_id = str(params.get("listing_id") or "")
    listing = next(
        (
            row
            for row in _editable_listings(client, vendor["vendor_id"])
            if str(row.get("id")) == listing_id
        ),
        None,
    )
    delta = params.get("delta")
    if listing is None or not isinstance(delta, int) or not 0 < abs(delta) <= _MAX_DELTA:
        return "That stock change was not saved. Use the app."
    try:
        step = int(listing.get("unit_step_milli") or 1000)
    except (TypeError, ValueError):
        step = 1000
    try:
        adjust_stock(
            _Service(client),
            p_actor_id=vendor["owner_user_id"],
            p_vendor_id=vendor["vendor_id"],
            p_listing_id=listing_id,
            p_location_id=None,
            p_operation_id=str(uuid5(NAMESPACE_URL, f"whatsapp-stock:{pending_id}")),
            p_delta=delta,
            p_reason="whatsapp",
            p_sale_unit=str(listing.get("sale_unit") or "each"),
            p_unit_step_milli=step,
        )
    except AppError as exc:
        logger.info("whatsapp.stock_refused", extra={"code": exc.code})
        if exc.code == "stock.location_required":
            return "This product keeps stock per branch. Change it in the app."
        if exc.code == "stock.unavailable":
            # Unknown outcome: a resent message is a new operation and could count twice.
            return "We could not confirm that change. Check the stock in the app first."
        return "That stock change was not saved. Use the app."
    return f"Stock {_signed(delta)} on {_title(listing)}."
