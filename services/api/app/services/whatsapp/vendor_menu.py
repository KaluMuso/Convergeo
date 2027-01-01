"""Numbered vendor menu and shop-scoped order and product summaries.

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
from app.services.whatsapp.bindings import resolve_bound_vendor
from app.services.whatsapp.confirmations import SWITCHED_OFF, ask
from app.services.whatsapp.flags import (
    WA_VENDOR_ADD_PRODUCT,
    WA_VENDOR_MENU,
    WA_VENDOR_SHOP,
    WA_VENDOR_STOCK,
    flag_enabled,
)
from app.services.whatsapp.reply import queue_session_reply

logger = logging.getLogger(__name__)

# Stable numbers prevent a switch change from redirecting an old reply.
_COMMANDS = {
    "1": ("TODAY — work waiting", WA_VENDOR_MENU),
    "2": ("ORDERS — open orders", WA_VENDOR_MENU),
    "3": ("ORDER <code> — items and next step", WA_VENDOR_MENU),
    "4": ("LOW — 3 or fewer left", WA_VENDOR_MENU),
    "5": ("DRAFTS — unfinished or in review", WA_VENDOR_MENU),
    "6": ("ACCEPT <code>", WA_VENDOR_MENU),
    "7": ("PACK <code>", WA_VENDOR_MENU),
    "8": ("READY <code>", WA_VENDOR_MENU),
    "9": ("SHOP — shop details", WA_VENDOR_SHOP),
    "10": ("HOURS mon 08:00-17:00", WA_VENDOR_SHOP),
    "11": ("LANDMARK <place>", WA_VENDOR_SHOP),
    "12": ("LOGO — how to set it", WA_VENDOR_SHOP),
    "13": ("STOCK <name> +2 or -2", WA_VENDOR_STOCK),
    "14": ("ADD <name> <price>", WA_VENDOR_ADD_PRODUCT),
}
_GREETINGS = {"hi", "hello", "menu", "start", "help", "vendor"}


def menu_text(client: Any) -> str:
    enabled = {WA_VENDOR_MENU}
    for flag in (WA_VENDOR_SHOP, WA_VENDOR_STOCK, WA_VENDOR_ADD_PRODUCT):
        if flag_enabled(client, flag):
            enabled.add(flag)
    lines = ["Shop menu. Send a number or word with any details."]
    lines.extend(f"{n}. {label}" for n, (label, flag) in _COMMANDS.items() if flag in enabled)
    return "\n".join(lines)


def clean_command(text: str) -> str:
    return " ".join(text.split()).rstrip(" .!?;,:…！。？")


def normalize_command(client: Any, text: str, *, photo: bool = False) -> str:
    clean = clean_command(text)
    verb, space, args = clean.partition(" ")
    # With a photo the first word can be part of the product name.
    if photo and (verb not in _COMMANDS or _COMMANDS[verb][1] != WA_VENDOR_ADD_PRODUCT):
        return clean
    if verb in _COMMANDS and flag_enabled(client, WA_VENDOR_MENU):
        label, flag = _COMMANDS[verb]
        if flag == WA_VENDOR_MENU or flag_enabled(client, flag):
            verb = label.split()[0]
    return verb.lower() + space + args


_OPEN_STATUSES = ("placed", "confirmed", "processing")
_SHOWN = 10
_NO_MATCH = "That code does not match one of your open orders. Reply TODAY for codes."


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _orders(client: Any, vendor_id: str) -> list[dict[str, Any]]:
    response = (
        client.table("orders")
        .select("id, status, fulfilment, delivery_fee_ngwee, order_items(qty, unit_price_ngwee)")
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


def _work_orders(client: Any, vendor_id: str) -> list[dict[str, Any]]:
    """Page through the outstanding work, including orders awaiting handover."""
    orders: list[dict[str, Any]] = []
    page_size = 200
    while True:
        page = _rows(
            client.table("orders")
            .select("id, status")
            .eq("vendor_id", vendor_id)
            .in_("status", [*_OPEN_STATUSES, "ready"])
            .order("created_at")
            .order("id")
            .range(len(orders), len(orders) + page_size - 1)
            .execute()
        )
        orders.extend(page)
        if len(page) < page_size:
            return orders


def _today(orders: list[dict[str, Any]]) -> str:
    lines = ["Today"]
    for status, label in (
        ("placed", "Accept"),
        ("confirmed", "Pack"),
        ("processing", "Mark ready"),
        ("ready", "Hand over"),
    ):
        codes = [str(row["id"])[:8] for row in orders if row["status"] == status]
        shown = ", ".join(codes[:3])
        if len(codes) > 3:
            shown += " and more"
        lines.append(f"{label} ({len(codes)}) {shown}".strip())
    return "\n".join(lines)


def _detail(client: Any, vendor_id: str, token: str) -> str:
    match = _match_order(_work_orders(client, vendor_id), token)
    if match is None:
        return _NO_MATCH
    rows = _rows(
        client.table("orders")
        .select("id, status, fulfilment, order_items(qty, title_snapshot)")
        .eq("vendor_id", vendor_id)
        .eq("id", match["id"])
        .in_("status", [*_OPEN_STATUSES, "ready"])
        .limit(1)
        .execute()
    )
    if not rows:
        return _NO_MATCH
    order = rows[0]
    code = str(order["id"])[:8]
    mode = "Pickup" if order.get("fulfilment") == "pickup" else "Delivery"
    step = {
        "placed": f"ACCEPT {code}",
        "confirmed": f"PACK {code}",
        "processing": f"READY {code}",
        "ready": "Hand over using the app.",
    }
    lines = [f"{code} · {mode}"]
    items = order.get("order_items") or []
    for item in items[:_SHOWN]:
        title = " ".join(str(item.get("title_snapshot") or "Item").split())[:55]
        lines.append(f"{item['qty']} × {title}")
    if len(items) > _SHOWN:
        lines.append("More items in the app.")
    lines.append(f"Next: {step[order['status']]}")
    return "\n".join(lines)


def _products(client: Any, vendor_id: str, verb: str) -> str:
    query = (
        client.table("vendor_listings")
        .select("title_override, stock_qty, status, products(name,status)")
        .eq("vendor_id", vendor_id)
    )
    if verb == "low":
        query = (
            query.eq("status", "active")
            .eq("stock_mode", "tracked")
            .lte("stock_qty", 3)
            .order("stock_qty")
            .limit(_SHOWN + 1)
        )
    else:
        query = query.eq("status", "draft").order("created_at").limit(_SHOWN + 1)
    listings = _rows(query.execute())
    if verb == "drafts" and len(listings) <= _SHOWN:
        # Filter at the database so a long catalogue cannot hide pending products.
        pending = (
            client.table("vendor_listings")
            .select("title_override, status, products!inner(name,status)")
            .eq("vendor_id", vendor_id)
            .eq("status", "active")
            .eq("products.status", "pending_moderation")
            .order("created_at")
            .limit(_SHOWN + 1 - len(listings))
            .execute()
        )
        listings.extend(_rows(pending))
    lines = []
    for row in listings:
        product = row.get("products") or {}
        title = " ".join(
            str(row.get("title_override") or product.get("name") or "Untitled").split()
        )[:55]
        if verb == "low":
            lines.append(f"{title}: {row['stock_qty']} left")
        elif row["status"] == "draft":
            lines.append(f"{title}: unfinished")
        elif product.get("status") == "pending_moderation":
            lines.append(f"{title}: waiting for approval")
        if len(lines) > _SHOWN:
            lines[-1] = "More in the app."
            break
    if not lines:
        return "No low stock." if verb == "low" else "No unfinished products or approvals waiting."
    return "\n".join(lines)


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
    command = normalize_command(client, text)
    vendor = resolve_bound_vendor(client, phone, require_opt_in=command == "start")
    if vendor is None:
        return False

    verb, _, token = command.partition(" ")
    vendor_id = vendor["vendor_id"]

    def reply(body: str) -> bool:
        queue_session_reply(
            client,
            vendor_id=vendor["vendor_id"],
            to_phone=phone,
            body=body,
            inbound_message_id=inbound_message_id,
        )
        return True

    if command in _GREETINGS or (command == "shop" and not flag_enabled(client, WA_VENDOR_SHOP)):
        return reply(menu_text(client))
    if command == "orders":
        return reply(_format_orders(_orders(client, vendor_id)))
    if command == "today":
        return reply(_today(_work_orders(client, vendor_id)))
    if command in {"low", "drafts"}:
        return reply(_products(client, vendor_id, command))
    if not token and verb in {"hours", "landmark", "stock", "add"}:
        for label, flag in _COMMANDS.values():
            if label.split()[0].lower() == verb and flag_enabled(client, flag):
                return reply(f"Send {label}")
    if verb not in {"order", "accept", "pack", "ready"}:
        return False
    if not token:
        return reply(f"Send {verb.upper()} followed by the order code. Reply ORDERS for codes.")
    if verb == "order":
        return reply(_detail(client, vendor_id, token))
    order = _match_order(_orders(client, vendor_id), token)
    if order is None or not order.get("id"):
        return reply(_NO_MATCH)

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
