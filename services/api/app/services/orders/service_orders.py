"""Service orders inside the shared orders table.

A booked service is an order too (it carries the payment), but it is not a parcel: it goes
from paid to "provider done" to "customer confirmed" through ``job_completion`` and stays
``placed`` until then. Any packing, sending or pickup step would leave it unfinishable, so
those steps are refused for every actor and never offered. The provider can still turn the
job down, and anyone who may cancel an order can cancel it.
"""

from __future__ import annotations

from typing import Any

SERVICE_ITEM_KINDS = frozenset({"service_deposit", "service_balance"})

#: SQL predicate over an ``orders`` row aliased ``o``.
IS_SERVICE_ORDER_SQL = (
    "EXISTS (SELECT 1 FROM public.order_items svc_item WHERE svc_item.order_id = o.id "
    "AND svc_item.item_kind IN ('service_deposit', 'service_balance'))"
)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def has_service_item(items: list[dict[str, Any]]) -> bool:
    return any(str(item.get("item_kind")) in SERVICE_ITEM_KINDS for item in items)


def is_service_order(client: Any, order_id: str) -> bool:
    return has_service_item(
        _rows(client.table("order_items").select("item_kind").eq("order_id", order_id).execute())
    )


def paid_service_notice(client: Any, order_id: str) -> tuple[str, dict[str, Any]] | None:
    """(dedupe entity, payload) telling the provider their job is paid, or None for goods."""
    items = _rows(
        client.table("order_items")
        .select("id, item_kind, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    deposit = next((row for row in items if row.get("item_kind") == "service_deposit"), None)
    if deposit is None:
        return None
    links = _rows(
        client.table("order_item_services")
        .select("job_id, quote_id")
        .eq("order_item_id", str(deposit["id"]))
        .execute()
    )
    if not links or not links[0].get("quote_id"):
        return None
    job_id, quote_id = str(links[0]["job_id"]), str(links[0]["quote_id"])
    quotes = _rows(
        client.table("job_quotes").select("amount_ngwee").eq("id", quote_id).limit(1).execute()
    )
    if not quotes:
        return None
    return f"{job_id}:{quote_id}", {
        "job_id": job_id,
        "quote_id": quote_id,
        "deposit_ngwee": int(deposit["unit_price_ngwee"]),
        "total_job_ngwee": int(quotes[0]["amount_ngwee"]),
    }
