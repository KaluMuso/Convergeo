"""schema.org Order + ParcelDelivery JSON-LD for order status emails.

Gmail shows a tracking card only for senders registered with Google, but the markup is
harmless everywhere else. Built from the payload only (no extra queries); absent when the
payload has no order reference or track link, or the template has no status mapping.
"""

from __future__ import annotations

import json
from typing import Any

from app.services.payments.money import ngwee_to_major_str

MERCHANT_NAME = "Convergeo"

# Template → schema.org OrderStatus.
_ORDER_STATUS_BY_TEMPLATE: dict[str, str] = {
    "order_confirmed": "https://schema.org/OrderProcessing",
    "order_shipped": "https://schema.org/OrderInTransit",
    "order_ready_pickup": "https://schema.org/OrderPickupAvailable",
    "order_delivered": "https://schema.org/OrderDelivered",
}


def _offer(item: dict[str, Any]) -> dict[str, Any]:
    offered: dict[str, Any] = {"@type": "Product", "name": str(item.get("title") or "Item")}
    if item.get("image_url"):
        offered["image"] = str(item["image_url"])
    if item.get("item_url"):
        offered["url"] = str(item["item_url"])
    offer: dict[str, Any] = {
        "@type": "Offer",
        "itemOffered": offered,
        "priceCurrency": "ZMW",
    }
    price = item.get("unit_price_ngwee")
    if isinstance(price, int) and not isinstance(price, bool) and price > 0:
        offer["price"] = ngwee_to_major_str(price)  # Decimal-based, never float
    qty = item.get("qty")
    if isinstance(qty, int) and not isinstance(qty, bool) and qty > 0:
        offer["eligibleQuantity"] = {"@type": "QuantitativeValue", "value": qty}
    return offer


def build_order_jsonld(template: str, payload: dict[str, Any]) -> str:
    """``<script type="application/ld+json">`` block, or ``""`` when not applicable."""
    status = _ORDER_STATUS_BY_TEMPLATE.get(template)
    order_number = str(payload.get("order_reference") or "").strip()
    track_url = str(payload.get("track_url") or "").strip()
    if status is None or not order_number or not track_url:
        return ""
    pickup = template == "order_ready_pickup" or payload.get("fulfilment") == "pickup"
    delivery: dict[str, Any] = {
        "@type": "ParcelDelivery",
        "trackingUrl": track_url,
        "hasDeliveryMethod": (
            "https://schema.org/OnSitePickup" if pickup else "https://schema.org/ParcelService"
        ),
    }
    landmark = str(payload.get("address_label") or "").strip()
    if landmark and not pickup:
        # Landmark text only; never phone or coordinates.
        delivery["deliveryAddress"] = {
            "@type": "PostalAddress",
            "streetAddress": landmark,
            "addressCountry": "ZM",
        }
    data: dict[str, Any] = {
        "@context": "http://schema.org",
        "@type": "Order",
        "merchant": {"@type": "Organization", "name": MERCHANT_NAME},
        "orderNumber": order_number,
        "orderStatus": status,
        "url": str(payload.get("order_url") or track_url),
        "orderDelivery": delivery,
    }
    items = payload.get("items")
    if isinstance(items, list):
        offers = [_offer(i) for i in items if isinstance(i, dict)]
        if offers:
            data["acceptedOffer"] = offers
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # A value containing "</script>" must not be able to close the block.
    body = body.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{body}</script>'
