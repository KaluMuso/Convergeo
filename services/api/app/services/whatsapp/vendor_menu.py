"""Vendor hi-menu: list orders, accept, pack, and mark ready.

Flag ``wa_vendor_menu`` (default off). Decline is not offered here: rejecting
an order can start a refund, and this lane does not touch money.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

from app.errors import AppError
from app.services.notifications.templates.whatsapp import format_k
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.confirmations import SWITCHED_OFF, ask
from app.services.whatsapp.flags import WA_VENDOR_MENU, flag_enabled
from app.services.whatsapp.identity import resolve_vendor_owner
from app.services.whatsapp.reply import queue_session_reply

logger = logging.getLogger(__name__)

_MENU = (
    "Convergeo shop menu.\n"
    "ORDERS — your open orders\n"
    "ACCEPT <code> — accept an order\n"
    "PACK <code> — start packing it\n"
    "READY <code> — mark it ready\n"
    "Reply with one of those. A change asks you to reply YES <code> first. "
    "Photos, hours and stock stay in the app until those switches are on."
)
_OPEN_STATUSES = ("placed", "confirmed", "processing")
_SHOWN = 10


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _orders(client: Any, vendor_id: str) -> list[dict[str, Any]]:
    response = (
        client.table("orders")
        .select(
            "id, status, fulfilment, delivery_fee_ngwee, order_items(qty, unit_price_ngwee)"
        )
        .eq("vendor_id", vendor_id)
        .in_("status", list(_OPEN_STATUSES))
        .order("created_at")
        .limit(200)
        .execute()
    )
    return _rows(response)


def _total_ngwee(order: dict[str, Any]) -> int:
    """Items plus delivery: ``orders`` has no total column."""
    items = order.get("order_items")
    lines = items if isinstance(items, list) else []
    return sum(int(row["qty"]) * int(row["unit_price_ngwee"]) for row in lines) + int(
        order.get("delivery_fee_ngwee") or 0
    )


def _format_orders(orders: list[dict[str, Any]]) -> str:
    if not orders:
        return "No orders waiting. Reply ORDERS any time."
    lines = ["Your orders:"]
    for order in orders[:_SHOWN]:
        code = str(order.get("id") or "")[:8]
        status = str(order.get("status") or "")
        amount = format_k(_total_ngwee(order))
        lines.append(f"{code} {status} {amount}".strip())
    if len(orders) > _SHOWN:
        lines.append(f"{len(orders) - _SHOWN} more in the app.")
    lines.append("Reply ACCEPT <code>, PACK <code> or READY <code>.")
    return "\n".join(lines)


def _match_order(orders: list[dict[str, Any]], token: str) -> dict[str, Any] | None:
    needle = token.strip().lower()
    if len(needle) < 4:
        return None
    matches = [order for order in orders if str(order.get("id") or "").lower().startswith(needle)]
    if len(matches) != 1:
        return None
    return matches[0]


def handle_vendor_menu(
    client: Any,
    *,
    phone: str,
    text: str,
    inbound_message_id: str | None,
) -> bool:
    """Handle a vendor menu command. False means this message is not ours."""
    if not flag_enabled(client, WA_VENDOR_MENU):
        return False
    if not whatsapp_recipient_allowed(phone):
        return False
    vendor = resolve_vendor_owner(client, phone)
    if vendor is None:
        return False

    raw = text.strip()
    command = raw.lower()
    if command in {"hi", "hello", "menu", "orders"}:
        if command == "orders":
            body = _format_orders(_orders(client, vendor["vendor_id"]))
        else:
            body = _MENU
        queue_session_reply(
            client, to_phone=phone, body=body, inbound_message_id=inbound_message_id
        )
        return True

    parts = command.split(maxsplit=1)
    verb = parts[0] if parts else ""
    if verb not in {"accept", "pack", "ready"} or len(parts) != 2:
        return False

    order = _match_order(_orders(client, vendor["vendor_id"]), parts[1])
    if order is None or not order.get("id"):
        queue_session_reply(
            client,
            to_phone=phone,
            body="That code does not match one of your open orders. Reply ORDERS.",
            inbound_message_id=inbound_message_id,
        )
        return True

    label = {"accept": "Accept", "pack": "Start packing", "ready": "Mark ready"}[verb]
    short = str(order["id"])[:8]
    ask(
        client,
        vendor=vendor,
        phone=phone,
        action="order",
        params={"order_id": str(order["id"]), "verb": verb},
        question=f"{label}: order {short}, {format_k(_total_ngwee(order))}?",
        inbound_message_id=inbound_message_id,
    )
    return True


def run_order_action(
    client: Any, *, vendor: dict[str, str], params: dict[str, Any], pending_id: str
) -> str:
    """Run a confirmed ACCEPT, PACK or READY against the order as it is now."""
    if not flag_enabled(client, WA_VENDOR_MENU):
        return SWITCHED_OFF
    verb = str(params.get("verb") or "")
    order_id = str(params.get("order_id") or "")
    order = next(
        (row for row in _orders(client, vendor["vendor_id"]) if str(row.get("id")) == order_id),
        None,
    )
    if order is None or verb not in {"accept", "pack", "ready"}:
        return "That order is no longer open. Reply ORDERS."

    # Imported here: the router imports notification modules that import this package.
    from app.routers.vendor_orders import VendorActionName, run_vendor_order_action

    action: VendorActionName
    if verb == "accept":
        action = "confirm"
    elif verb == "pack":
        action = "pack"
    elif str(order.get("fulfilment") or "") == "pickup":
        action = "ready_for_pickup"
    else:
        action = "ready_for_collection"
    try:
        outcome = run_vendor_order_action(
            SimpleNamespace(client=client),
            vendor_id=vendor["vendor_id"],
            actor_user_id=vendor["owner_user_id"],
            order_id=str(order["id"]),
            action=action,
        )
    except AppError as exc:
        logger.info(
            "whatsapp.vendor_order_refused",
            extra={"code": exc.code, "vendor_id": vendor["vendor_id"]},
        )
        return "That order cannot take that step right now. Reply ORDERS."

    body = f"Done. The order is now {outcome.to_status}."
    code = str(order["id"])[:8]
    if action == "confirm":
        body = f"{body} Reply PACK {code} when you start packing."
    elif action == "pack":
        body = f"{body} Reply READY {code} when it is packed."
    return body
