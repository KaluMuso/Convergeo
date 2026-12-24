"""schema.org Order JSON-LD in order emails: valid, safe, and absent when not applicable."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.email_markup import build_order_jsonld

PAYLOAD: dict[str, Any] = {
    "order_reference": "ABCD1234",
    "track_url": "https://vergeo5.com/en/account/orders/o1",
    "order_url": "https://vergeo5.com/en/account/orders/o1",
    "address_label": "Near Shoprite, Kabulonga",
    "items": [
        {
            "title": "Kettle 1L",
            "qty": 2,
            "unit_price_ngwee": 8050,
            "image_url": "https://res.cloudinary.com/x/image/upload/a.jpg",
            "item_url": "https://vergeo5.com/en/p/kettle",
        }
    ],
}


def _parse(block: str) -> dict[str, Any]:
    match = re.fullmatch(r'<script type="application/ld\+json">(.*)</script>', block, re.S)
    assert match, block
    data: dict[str, Any] = json.loads(match.group(1))
    return data


@pytest.mark.parametrize(
    ("template", "status"),
    [
        ("order_confirmed", "OrderProcessing"),
        ("order_shipped", "OrderInTransit"),
        ("order_ready_pickup", "OrderPickupAvailable"),
        ("order_delivered", "OrderDelivered"),
    ],
)
def test_order_status_mapping(template: str, status: str) -> None:
    data = _parse(build_order_jsonld(template, PAYLOAD))
    assert data["@type"] == "Order"
    assert data["orderStatus"] == f"https://schema.org/{status}"
    assert data["orderNumber"] == "ABCD1234"
    assert data["orderDelivery"]["@type"] == "ParcelDelivery"
    assert data["orderDelivery"]["trackingUrl"] == PAYLOAD["track_url"]
    assert data["merchant"]["name"] == "Convergeo"


def test_offer_price_is_exact_decimal_string() -> None:
    data = _parse(build_order_jsonld("order_confirmed", PAYLOAD))
    offer = data["acceptedOffer"][0]
    assert offer["price"] == "80.50"
    assert offer["priceCurrency"] == "ZMW"
    assert offer["eligibleQuantity"]["value"] == 2


def test_no_phone_or_coordinates_and_pickup_has_no_address() -> None:
    noisy = {**PAYLOAD, "phone": "+260971111111", "lat": -15.4, "lng": 28.3}
    block = build_order_jsonld("order_shipped", noisy)
    assert "260971111111" not in block and "-15.4" not in block
    pickup = _parse(build_order_jsonld("order_ready_pickup", PAYLOAD))
    assert "deliveryAddress" not in pickup["orderDelivery"]
    assert pickup["orderDelivery"]["hasDeliveryMethod"] == "https://schema.org/OnSitePickup"


@pytest.mark.parametrize("template", ["order_cancelled", "payment_received", "order_receipt"])
def test_absent_for_templates_without_a_status_mapping(template: str) -> None:
    assert build_order_jsonld(template, PAYLOAD) == ""


@pytest.mark.parametrize("missing", ["order_reference", "track_url"])
def test_absent_without_reference_or_track_link(missing: str) -> None:
    assert build_order_jsonld("order_shipped", {**PAYLOAD, missing: ""}) == ""


def test_script_injection_in_values_cannot_close_the_block() -> None:
    evil = {**PAYLOAD, "address_label": "</script><script>alert(1)</script>"}
    block = build_order_jsonld("order_shipped", evil)
    assert block.count("</script>") == 1
    assert "<script>alert" not in block
    assert _parse(block)["orderDelivery"]["deliveryAddress"]["streetAddress"].startswith(
        "</script>"
    )


def test_rendered_email_embeds_markup_once_and_stays_small(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")
    _, html_body, _, _ = render_email_html("order_shipped", payload=PAYLOAD)
    assert html_body.count("application/ld+json") == 1
    assert len(html_body.encode()) < 100_000  # Gmail clips at ~102KB


@pytest.mark.parametrize("flag", [None, "", "false", "1"])
def test_rendered_email_has_no_markup_unless_flag_is_true(
    monkeypatch: pytest.MonkeyPatch, flag: str | None
) -> None:
    if flag is None:
        monkeypatch.delenv("ORDER_EMAILS_V2", raising=False)
    else:
        monkeypatch.setenv("ORDER_EMAILS_V2", flag)
    _, html_body, _, _ = render_email_html("order_shipped", payload=PAYLOAD)
    assert "ld+json" not in html_body


def test_rendered_email_without_markup_for_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")
    _, html_body, _, _ = render_email_html("order_cancelled", payload=PAYLOAD)
    assert "ld+json" not in html_body
