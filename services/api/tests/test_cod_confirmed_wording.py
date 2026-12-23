"""#1956: a cash-on-delivery customer is never told Convergeo holds their money."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.notifications import lifecycle
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.templates.sms import render_sms_body
from tests.test_event_wiring import ORDER_ID, _outbox
from tests.test_lifecycle_notifications import _client

HELD = "held safely by Convergeo"


def _email_body(extra: dict[str, Any]) -> str:
    payload = {"order_reference": "11111111", "total_ngwee": 20000, **extra}
    return render_email_html("order_confirmed", payload=payload)[1]


def _sms(extra: dict[str, Any]) -> str:
    payload = {"order_reference": "11111111", "total_ngwee": 20000, **extra}
    return render_sms_body("order_confirmed", payload) or ""


def test_cash_email_makes_no_held_claim() -> None:
    body = _email_body({"cod": True})
    assert HELD not in body
    assert "You pay when your order arrives" in body


def test_cash_sms_makes_no_held_claim() -> None:
    text = _sms({"cod": True})
    assert HELD not in text
    assert "You pay when your order arrives" in text


def test_prepaid_customers_see_the_same_held_line_as_before() -> None:
    assert HELD in _email_body({"cod": False})
    assert HELD in _sms({"cod": False})


@pytest.mark.parametrize("extra", [{}, {"cod": None}, {"cod": "yes"}])
def test_unknown_payment_method_makes_no_claim(extra: dict[str, Any]) -> None:
    assert HELD not in _email_body(extra)
    assert HELD not in _sms(extra)


@pytest.mark.parametrize("cod", [True, False])
def test_accept_carries_the_orders_cod_flag(cod: bool) -> None:
    client = _client()
    client.tables["orders"].rows[0]["cod"] = cod
    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)
    (row,) = _outbox(client)
    assert row["payload"]["cod"] is cod
