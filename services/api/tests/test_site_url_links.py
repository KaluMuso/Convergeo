"""Customer links point at the environment's own site; messages show the short order number."""

from __future__ import annotations

import pytest
from app.core.site_url import PROD_SITE_URL, STAGING_SITE_URL, public_site_url
from app.services.notifications.templates import whatsapp
from app.services.orders.email_context import order_links
from app.services.orders.events import emit_order_lifecycle
from tests.test_event_wiring import (
    CUSTOMER_ID,
    ORDER_ID,
    VENDOR_ID,
    _fresh_client,
    _outbox,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PUBLIC_SITE_URL", raising=False)
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("WHATSAPP_ORDER_TEMPLATES_V2", raising=False)


def test_default_is_production() -> None:
    assert public_site_url() == PROD_SITE_URL


def test_staging_process_links_to_the_staging_customer_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "staging")
    assert public_site_url() == STAGING_SITE_URL == "https://customer.staging.vergeo5.com"
    assert order_links(ORDER_ID)["track_url"] == f"{STAGING_SITE_URL}/en/account/orders/{ORDER_ID}"


def test_explicit_public_site_url_wins_and_loses_its_trailing_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://example.test/")
    assert public_site_url() == "https://example.test"


def test_blank_public_site_url_falls_back_to_the_environment_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PUBLIC_SITE_URL", "   ")
    monkeypatch.setenv("ENV", "staging")
    assert public_site_url() == STAGING_SITE_URL


def test_production_never_links_to_staging(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "production")
    assert public_site_url() == PROD_SITE_URL


def test_out_for_delivery_fallback_link_uses_the_environment_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("WHATSAPP_ORDER_TEMPLATES_V2", "true")
    rendered = whatsapp.render_whatsapp_template(
        "order_shipped",
        {"to": "+260971715270", "order_reference": "2D9521A0", "tracking_info": "Courier: Sam."},
    )
    assert rendered.meta_template_name == "out_for_delivery"
    assert rendered.body_parameters[2] == f"{STAGING_SITE_URL}/en/account/orders"


def _shipped(client: object) -> dict[str, object]:
    emit_order_lifecycle(
        client,
        event="order_shipped",
        order_row={"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID},
        extra={"tracking_info": "Courier: our rider."},
    )
    rows = _outbox(client)  # type: ignore[arg-type]
    assert len(rows) == 1
    payload = rows[0]["payload"]
    assert isinstance(payload, dict)
    return payload


def test_courier_pickup_message_shows_the_short_order_number_not_the_uuid() -> None:
    payload = _shipped(_fresh_client())
    assert payload["order_reference"] == ORDER_ID.replace("-", "")[:8].upper()
    assert len(str(payload["order_reference"])) == 8
    # The full id is still carried for the link and for dedupe.
    assert payload["order_id"] == ORDER_ID


def test_an_explicit_reference_on_the_order_row_is_kept() -> None:
    client = _fresh_client()
    emit_order_lifecycle(
        client,
        event="order_shipped",
        order_row={
            "id": ORDER_ID,
            "customer_id": CUSTOMER_ID,
            "vendor_id": VENDOR_ID,
            "reference": "ABCD1234",
        },
        extra={"tracking_info": "Courier: our rider."},
    )
    assert _outbox(client)[0]["payload"]["order_reference"] == "ABCD1234"


def test_shipped_message_parameters_carry_short_number_and_staging_link(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("WHATSAPP_ORDER_TEMPLATES_V2", "true")
    payload = dict(_shipped(_fresh_client()))
    payload["to"] = "+260971715270"
    rendered = whatsapp.render_whatsapp_template("order_shipped", payload)
    ref, _note, link = rendered.body_parameters
    assert ref == ORDER_ID.replace("-", "")[:8].upper()
    assert link.startswith(STAGING_SITE_URL)
    assert "vergeo5.com/en" not in link.replace("customer.staging.vergeo5.com", "")
