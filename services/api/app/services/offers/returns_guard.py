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

from typing import Any

from app.errors import AppError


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


def assert_service_booking_not_consumed(service_client: Any, order_id: str) -> None:
    """No refund of a bundle's service order while a set order still rides on it.

    The other members keep their share of the bundle discount only while the booked
    service stands, so the service is refunded only after the set order is cancelled.
    """
    items = _rows(
        service_client.client.table("order_items")
        .select("id, item_kind, offer_id")
        .eq("order_id", order_id)
        .execute()
    )
    for item in items:
        if item.get("item_kind") != "service_deposit" or item.get("offer_id") is None:
            continue
        users = _rows(
            service_client.client.table("order_items")
            .select("id, orders!inner(status, checkout_groups(status))")
            .eq("offer_snapshot->>service_order_item_id", str(item["id"]))
            .neq("orders.status", "cancelled")
            .execute()
        )
        for user in users:
            order = user.get("orders")
            group = order.get("checkout_groups") if isinstance(order, dict) else None
            if isinstance(group, dict) and group.get("status") in ("expired", "abandoned"):
                continue
            raise AppError(
                code="offers.service_booking_in_use",
                message="This service booking is part of a bundle order and cannot be refunded",
                http_status=409,
                details={"message_key": "offers.service_booking_in_use"},
            )
