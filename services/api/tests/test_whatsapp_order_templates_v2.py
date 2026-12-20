"""order_accepted / out_for_delivery replace the wording of order_confirmed / order_shipped."""

from __future__ import annotations

import pytest
from app.services.notifications.templates.whatsapp import (
    TemplateRenderError,
    render_whatsapp_template,
)

BASE = {"to": "+260971000001", "locale": "en", "order_reference": "ABCDEF12"}
CONFIRMED = {**BASE, "total_ngwee": 12345, "track_url": "https://vergeo5.com/en/orders/abc"}
SHIPPED = {**BASE, "tracking_info": "Rider Joe, 0971000002"}


def test_default_off_keeps_existing_templates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WHATSAPP_ORDER_TEMPLATES_V2", raising=False)
    assert render_whatsapp_template("order_confirmed", CONFIRMED).meta_template_name == (
        "order_confirmed"
    )
    assert render_whatsapp_template("order_shipped", SHIPPED).meta_template_name == "order_shipped"


def test_v2_on_renders_new_names_and_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_ORDER_TEMPLATES_V2", "true")
    accepted = render_whatsapp_template("order_confirmed", {**CONFIRMED, "vendor_name": "Kamwala"})
    assert accepted.meta_template_name == "order_accepted"
    assert accepted.body_parameters == ("ABCDEF12", "Kamwala", CONFIRMED["track_url"])
    delivery = render_whatsapp_template("order_shipped", SHIPPED)
    assert delivery.meta_template_name == "out_for_delivery"
    assert delivery.body_parameters[:2] == ("ABCDEF12", "Rider Joe, 0971000002")
    assert delivery.body_parameters[2].startswith("https://vergeo5.com/")


def test_v2_shop_name_falls_back_and_required_fields_still_required(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_ORDER_TEMPLATES_V2", "true")
    assert render_whatsapp_template("order_confirmed", CONFIRMED).body_parameters[1] == "the shop"
    with pytest.raises(TemplateRenderError):
        render_whatsapp_template("order_shipped", BASE)


def test_v2_switch_only_accepts_true(monkeypatch: pytest.MonkeyPatch) -> None:
    for value in ("", "1", "yes", "false"):
        monkeypatch.setenv("WHATSAPP_ORDER_TEMPLATES_V2", value)
        assert render_whatsapp_template("order_confirmed", CONFIRMED).meta_template_name == (
            "order_confirmed"
        )
