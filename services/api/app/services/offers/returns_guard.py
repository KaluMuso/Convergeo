"""W8: a free-gift order line cannot be returned or refunded on its own.

The gift was priced 0, so it carries no refundable value; its reference value
lives on the line (``list_unit_price_ngwee``) for the vendor. When the paid
parent line is returned, the gift travels back with it; the vendor return
queue lists it (``bundled_gifts`` in returns/lane1.py) with that value.

The service line of a bundle (``service_deposit`` / ``service_balance`` priced by
an offer) is not a goods return either: it is a booking whose escrow is settled by
the service cancel / dispute path, at the amount actually paid. Letting it into the
goods-return lanes would refund the bundle-allocated price while the other members
keep their share of the discount, so the guard refuses it.
"""

from __future__ import annotations

import logging
from typing import Any

from app.errors import AppError

logger = logging.getLogger(__name__)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


SERVICE_ITEM_KINDS = frozenset({"service_deposit", "service_balance"})


def assert_not_offer_gift(service_client: Any, order_item_id: str) -> None:
    """Guard of the goods-return lanes: no free gift alone, no offer-priced service line."""
    rows = _rows(
        service_client.client.table("order_items")
        .select("id, is_offer_gift, offer_parent_item_id, item_kind, offer_id")
        .eq("id", order_item_id)
        .execute()
    )
    if rows and rows[0].get("is_offer_gift") is True:
        raise AppError(
            code="returns.offer_gift_not_returnable",
            message="A free gift cannot be returned on its own",
            http_status=409,
            details={
                "message_key": "returns.errors.offerGiftNotReturnable",
                "parent_order_item_id": rows[0].get("offer_parent_item_id"),
            },
        )
    if (
        rows
        and rows[0].get("item_kind") in SERVICE_ITEM_KINDS
        and rows[0].get("offer_id") is not None
    ):
        raise AppError(
            code="returns.offer_service_not_returnable",
            message="A bundle service booking is cancelled or disputed, not returned",
            http_status=409,
            details={"message_key": "returns.errors.offerServiceNotReturnable"},
        )


def assert_service_booking_not_consumed(
    service_client: Any,
    order_id: str,
    *,
    allow_override: bool = False,
    actor: str | None = None,
    reason: str = "",
) -> None:
    """No refund of a bundle's service order while a set order still rides on it.

    The other members keep their share of the bundle discount only while the booked
    service stands, so a customer or vendor self-service refund waits until the set
    order is cancelled. An admin or a resolved dispute (``allow_override``) is never
    blocked, so the customer's money is not stranded: the override is audit-logged and
    the set's discount is then the vendor's cost (the set order keeps what it paid).
    A service order that is already cancelled has passed the authority check and is
    not blocked either.
    """
    items = _rows(
        service_client.client.table("order_items")
        .select("id, item_kind, offer_id, orders!inner(status)")
        .eq("order_id", order_id)
        .execute()
    )
    for item in items:
        if item.get("item_kind") != "service_deposit" or item.get("offer_id") is None:
            continue
        parent = item.get("orders")
        if isinstance(parent, dict) and parent.get("status") == "cancelled":
            continue
        users = _rows(
            service_client.client.table("order_items")
            .select("id, order_id, orders!inner(status, checkout_groups(status))")
            .eq("offer_snapshot->>service_order_item_id", str(item["id"]))
            .neq("orders.status", "cancelled")
            .execute()
        )
        for user in users:
            order = user.get("orders")
            group = order.get("checkout_groups") if isinstance(order, dict) else None
            if isinstance(group, dict) and group.get("status") in ("expired", "abandoned"):
                continue
            if allow_override:
                _log_override(service_client, order_id, str(item["id"]), user, actor, reason)
                return
            raise AppError(
                code="offers.service_booking_in_use",
                message="This service booking is part of a bundle order and cannot be refunded",
                http_status=409,
                details={"message_key": "offers.service_booking_in_use"},
            )


def _log_override(
    service_client: Any,
    order_id: str,
    service_item_id: str,
    user: dict[str, Any],
    actor: str | None,
    reason: str,
) -> None:
    logger.warning(
        "offers.service_booking_override order=%s service_item=%s set_order=%s",
        order_id,
        service_item_id,
        user.get("order_id"),
    )
    row: dict[str, Any] = {
        "action": "offers.service_booking_override",
        "entity_type": "order",
        "entity_id": order_id,
        "after": {
            "service_order_item_id": service_item_id,
            "set_order_id": user.get("order_id"),
            "reason": reason,
            "set_discount_borne_by": "vendor",
        },
    }
    if actor:
        row["actor"] = actor
    # The override is only allowed with a record: a failed audit write fails the
    # refund before any money moves (the guard runs ahead of every write).
    try:
        service_client.client.table("audit_log").insert(row).execute()
    except Exception as exc:
        logger.exception("offers.service_booking_override audit write failed")
        raise AppError(
            code="offers.service_booking_override_audit_failed",
            message="Could not record the bundle service booking override; nothing refunded",
            http_status=503,
            details={"message_key": "offers.errors.overrideAuditFailed"},
        ) from exc
