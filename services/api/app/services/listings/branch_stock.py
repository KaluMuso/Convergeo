"""Seed per-branch stock rows when a vendor creates a tracked listing (R02-P08 / #1258)."""

from __future__ import annotations

from typing import Any

from app.errors import AppError
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.listings.field_errors import ListingIntent, listing_field_error, listing_issue


def listing_uses_branch_stock(*, stock_mode: str, fulfilment_mode: str, product_class: str) -> bool:
    """Whether checkout should treat this listing as branch-tracked after create."""
    if stock_mode != "tracked":
        return False
    if product_class == "E" or fulfilment_mode == "made_to_order":
        return False
    return True


def load_active_branch_location(
    service_client: ServiceRoleClient,
    vendor_id: str,
) -> dict[str, Any] | None:
    """Return the vendor's preferred active pickup branch (primary first)."""
    response = (
        service_client.client.table("vendor_locations")
        .select("id, vendor_id, status, is_primary")
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .order("is_primary", desc=True)
        .order("created_at", desc=False)
        .limit(1)
        .execute()
    )
    data = getattr(response, "data", None)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        row = data[0]
        if str(row.get("vendor_id")) == vendor_id:
            return row
    return None


def assert_branch_stock_publishable(
    service_client: ServiceRoleClient,
    *,
    vendor_id: str,
    stock_mode: str,
    stock_qty: int | None,
    fulfilment_mode: str,
    product_class: str,
    intent: ListingIntent,
) -> None:
    """Reject publish before insert when a stocked listing has nowhere to hold units."""
    if intent != "publish":
        return
    if not listing_uses_branch_stock(
        stock_mode=stock_mode,
        fulfilment_mode=fulfilment_mode,
        product_class=product_class,
    ):
        return
    qty = stock_qty if isinstance(stock_qty, int) else 0
    if qty <= 0:
        return
    if load_active_branch_location(service_client, vendor_id) is None:
        raise listing_field_error(
            intent=intent,
            fields=[
                listing_issue(
                    "shop_location",
                    "shop_location_required",
                    "Add your shop location on Profile before listing items with stock.",
                )
            ],
        )


def seed_listing_branch_stock_after_create(
    service_client: ServiceRoleClient,
    *,
    vendor_id: str,
    listing_id: str,
    stock_mode: str,
    stock_qty: int | None,
    fulfilment_mode: str,
    product_class: str,
) -> None:
    """Create ``listing_location_stock`` for a new listing when branch stock applies."""
    if not listing_uses_branch_stock(
        stock_mode=stock_mode,
        fulfilment_mode=fulfilment_mode,
        product_class=product_class,
    ):
        return

    location = load_active_branch_location(service_client, vendor_id)
    if location is None:
        return

    qty = stock_qty if isinstance(stock_qty, int) else 0
    location_id = str(location["id"])
    if str(location.get("vendor_id")) != vendor_id:
        raise AppError(
            code="internal_error",
            message="Branch location failed vendor isolation check",
            http_status=500,
        )

    service_client.client.table("listing_location_stock").insert(
        {
            "listing_id": listing_id,
            "location_id": location_id,
            "stock_qty": max(qty, 0),
        }
    ).execute()