"""One "we have your order" email per cash order, and one per acceptance (#1613)."""

from __future__ import annotations

from typing import Any, NamedTuple

import pytest
from app.services.notifications.adapters.email import render_email_html
from app.services.orders.cod_buyer_email import cod_buyer_email_sql
from tests.test_notification_inventory import _Client, _dispatcher, _enqueue

ORDER_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"


class _Sent(NamedTuple):
    templates: list[str | None]
    rows: list[dict[str, Any]]


def _sql(fulfilment: str = "delivery") -> str:
    return cod_buyer_email_sql(
        order_id=ORDER_ID,
        order_reference="0F8FAD5B",
        customer_id="cust-1",
        total_ngwee=12_500,
        fulfilment=fulfilment,
    )


def test_the_row_is_keyed_to_the_order_and_is_email_only() -> None:
    sql = _sql()
    assert f"'order.placed.buyer:{ORDER_ID}:email', 'email'" in sql
    assert "ON CONFLICT (dedupe_key) DO NOTHING" in sql


@pytest.mark.parametrize(
    ("fulfilment", "when"),
    [("delivery", "when it arrives"), ("pickup", "when you collect it")],
)
def test_email_says_the_shop_must_accept_and_what_to_pay(fulfilment: str, when: str) -> None:
    subject, body, _, _ = render_email_html(
        "order_placed",
        payload={"order_reference": "0F8FAD5B", "total_ngwee": 12_500, "fulfilment": fulfilment},
    )
    assert "We have your Convergeo order 0F8FAD5B" in subject
    assert "The shop still has to accept it." in body
    assert f"You pay <strong>K125.00</strong> {when}." in body
    assert "confirmed" not in body.lower()


async def _dispatch(
    *rows: tuple[str, str, dict[str, Any]],
    email_on: bool = True,
    live: frozenset[str] = frozenset({"email"}),
) -> _Sent:
    """Run the given ``(dedupe_key, template, payload)`` rows through the dispatcher."""
    client = _Client()
    if not email_on:
        client.tables["profiles"][0]["notif_prefs"] = {"email": False}
    for dedupe_key, template, payload in rows:
        channel = dedupe_key.rsplit(":", 1)[1]
        _enqueue(client, template, {"recipient_id": "cust-1", **payload}, channel)
        client.tables["notification_outbox"][-1]["dedupe_key"] = dedupe_key
    dispatcher, adapters = _dispatcher(client, live)
    await dispatcher.run_batch()
    assert not adapters["whatsapp"].sent
    return _Sent(
        [message.template for message in adapters["email"].sent],
        client.tables["notification_outbox"],
    )


_PLACED = (f"order.placed.buyer:{ORDER_ID}:email", "order_placed", {"order_id": ORDER_ID})
_CONFIRMED = (f"order_confirmed:{ORDER_ID}:whatsapp", "order_confirmed", {"order_id": ORDER_ID})


def _status(to_status: str) -> tuple[str, str, dict[str, Any]]:
    return (
        f"order-status-changed:{ORDER_ID}:{to_status}:whatsapp",
        "order_status_changed",
        {"order_id": ORDER_ID, "to_status": to_status},
    )


@pytest.mark.asyncio
async def test_placement_sends_one_email() -> None:
    assert (await _dispatch(_PLACED)).templates == ["order_placed"]


@pytest.mark.asyncio
async def test_it_never_goes_by_whatsapp_even_with_whatsapp_live_and_email_off() -> None:
    sent = await _dispatch(_PLACED, email_on=False, live=frozenset({"whatsapp", "email"}))
    assert sent.templates == []
    assert sent.rows[0]["payload"]["_suppressed"] is True


@pytest.mark.asyncio
async def test_acceptance_sends_one_email_not_two() -> None:
    sent = await _dispatch(_CONFIRMED, _status("confirmed"))
    assert sent.templates == ["order_confirmed"]
    assert sent.rows[1]["payload"]["suppression_reason"] == "covered_by_order_confirmed"


@pytest.mark.asyncio
async def test_the_status_row_still_goes_when_no_confirmation_was_queued() -> None:
    assert (await _dispatch(_status("confirmed"))).templates == ["order_status_changed"]


@pytest.mark.asyncio
async def test_later_status_changes_are_still_sent() -> None:
    sent = await _dispatch(_CONFIRMED, _status("shipped"))
    assert set(sent.templates) == {"order_confirmed", "order_status_changed"}
    assert len(sent.templates) == 2
