"""Ask before changing anything, then run it on ``YES <code>``.

A runner gets the stored parameters and returns the reply. It must check its
own flag again, because the flag may have changed since the question.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from importlib import import_module
from typing import Any

from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.confirm import (
    create_pending,
    find_used,
    parse_confirmation,
    record_result,
    take_pending,
)
from app.services.whatsapp.reply import queue_session_reply

logger = logging.getLogger(__name__)

SWITCHED_OFF = "That is switched off just now. Use the app."
_NOT_VALID = "That code is wrong or has expired. Send the command again."

# action -> (module, function). Imported on use to keep the lanes independent.
_RUNNERS: dict[str, tuple[str, str]] = {
    "order": ("app.services.whatsapp.vendor_menu", "run_order_action"),
    "shop": ("app.services.whatsapp.vendor_shop", "run_shop_action"),
    "stock": ("app.services.whatsapp.vendor_stock", "run_stock_action"),
}


def ask(
    client: Any,
    *,
    vendor: dict[str, str],
    phone: str,
    action: str,
    params: dict[str, Any],
    question: str,
    inbound_message_id: str | None,
) -> None:
    """Store the change and send the code. A repeated delivery sends nothing."""
    code = create_pending(
        client,
        vendor_id=vendor["vendor_id"],
        phone=phone,
        action=action,
        params=params,
        inbound_message_id=inbound_message_id,
    )
    if code is None:
        return
    queue_session_reply(
        client,
        vendor_id=vendor["vendor_id"],
        to_phone=phone,
        body=f"{question}\nReply YES {code} within 5 minutes to do it.",
        inbound_message_id=inbound_message_id,
    )


def handle_confirmation(
    client: Any,
    *,
    vendor: dict[str, str],
    phone: str,
    text: str,
    inbound_message_id: str | None,
) -> bool:
    code = parse_confirmation(text)
    if code is None or not whatsapp_recipient_allowed(phone):
        return False
    pending = take_pending(client, vendor_id=vendor["vendor_id"], phone=phone, code=code)
    reply_to = inbound_message_id
    runner = _RUNNERS.get(str(pending.get("action"))) if pending else None
    if pending is None:
        used = find_used(client, vendor_id=vendor["vendor_id"], phone=phone, code=code)
        body = _already_confirmed(used) if used else _NOT_VALID
        # One delivery can reach two workers. This reply must not take the
        # dedupe key that belongs to the result of the worker that runs it.
        if used and reply_to:
            reply_to = f"{reply_to}:repeat"
    elif runner is None:
        body = _NOT_VALID
    else:
        run: Callable[..., str] = getattr(import_module(runner[0]), runner[1])
        raw = pending.get("params")
        body = run(
            client,
            vendor=vendor,
            params=raw if isinstance(raw, dict) else {},
            pending_id=str(pending.get("id") or ""),
        )
        record_result(client, pending=pending, result=body)
    queue_session_reply(
        client,
        vendor_id=vendor["vendor_id"],
        to_phone=phone,
        body=body,
        inbound_message_id=reply_to,
    )
    return True


def _already_confirmed(used: dict[str, Any]) -> str:
    params = used.get("params")
    result = params.get("result") if isinstance(params, dict) else None
    if not result:
        return (
            "We already have your YES. Do not send the command again. "
            "The result will show here and in the app."
        )
    return (
        "You already confirmed that code and it ran once. Do not send the command again. "
        f"The answer was:\n{result}"
    )
