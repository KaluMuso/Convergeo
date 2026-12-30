"""#2275 review round 2: no order update vanishes, no phone in the email copy, one message per
change, and status emails get the same out-of-date check as WhatsApp."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from app.routers import vendor_orders
from app.services.notifications import lifecycle
from tests.test_event_wiring import CUSTOMER_ID, ORDER_ID, VENDOR_ID, _FakeClient, _FakeTable
from tests.test_event_wiring import _outbox as _fake_outbox
from tests.test_notification_inventory import _enqueue
from tests.test_whatsapp_order_send_checks import (
    STOPPED,
    _dispatcher,
    _fresh_client,
    _payload,
)


def _notices(to_status: str, fulfilment: str, from_status: str = "confirmed") -> _FakeClient:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    vendor_orders._queue_action_notices(
        SimpleNamespace(client=client),
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        vendor_id=VENDOR_ID,
        from_status=from_status,
        to_status=to_status,
        note="",
        fulfilment=fulfilment,
        refund_path=False,
    )
    return client


def _status_rows(client: _FakeClient) -> list[dict[str, Any]]:
    return [r for r in _fake_outbox(client) if r.get("template") == "order_status_changed"]


# 1. "Confirmed" always sends something, never a guessed amount ----------------------------


def test_confirmed_with_unreadable_lines_sends_the_plain_email_without_an_amount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    monkeypatch.setattr(lifecycle, "_service_client", lambda c: c)
    monkeypatch.setattr(lifecycle, "_order_row", lambda *_a: {"customer_id": CUSTOMER_ID})

    def _boom(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise ValueError("no readable lines")

    monkeypatch.setattr(lifecycle, "_confirmed_order_extras", _boom)
    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)

    rows = _status_rows(client)
    assert len(rows) == 1
    assert rows[0]["channel"] == "email"
    payload = rows[0]["payload"]
    assert payload["to_status"] == "confirmed"
    assert not {"total_ngwee", "amount", "amount_ngwee"} & set(payload)


# 2. The email copy after STOP never holds the phone number --------------------------------


@pytest.mark.asyncio
async def test_email_copy_after_stop_holds_no_phone_number() -> None:
    client = _fresh_client()
    _enqueue(client, "order_shipped", _payload())
    dispatcher, _ = _dispatcher(client)
    await dispatcher.run_batch()
    rows = client.tables["notification_outbox"]
    assert len(rows) == 2
    for row in rows:
        assert "+260970000001" not in json.dumps(row)
        assert "970000001" not in json.dumps(row)


# 3. Pickup "ready" is one message ---------------------------------------------------------


def test_pickup_ready_queues_no_generic_status_row() -> None:
    assert _status_rows(_notices("ready", "pickup", "processing")) == []


def test_delivery_ready_still_queues_the_status_row() -> None:
    assert len(_status_rows(_notices("ready", "delivery", "processing"))) == 1


def test_pickup_message_failure_falls_back_to_the_plain_ready_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()

    def _boom(**_k: Any) -> Any:
        raise RuntimeError("tokens down")

    monkeypatch.setattr(vendor_orders, "issue_pickup_tokens", _boom)
    vendor_orders._announce_ready_for_pickup(
        SimpleNamespace(client=client),
        order_row={"id": ORDER_ID, "customer_id": CUSTOMER_ID, "fulfilment": "pickup"},
    )
    rows = _status_rows(client)
    assert [r["channel"] for r in rows] == ["email"]


# 4. Status emails get the out-of-date check -----------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("to_status", "order_now", "goes_out"),
    [
        ("shipped", "cancelled", False),
        ("shipped", "delivered", False),
        ("processing", "shipped", False),
        ("ready", "completed", False),
        ("confirmed", "cancelled", False),
        ("shipped", "shipped", True),
        ("processing", "processing", True),
    ],
)
async def test_status_email_for_an_outgrown_status_is_dropped(
    to_status: str, order_now: str, goes_out: bool
) -> None:
    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    client.tables["orders"] = [{"id": ORDER_ID, "status": order_now}]
    payload = {"order_id": ORDER_ID, "customer_id": "cust-1", "recipient_id": "cust-1"}
    _enqueue(client, "order_status_changed", {**payload, "to_status": to_status}, channel="email")
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    assert bool(recorders["email"].sent) is goes_out
    if not goes_out:
        reason = client.tables["notification_outbox"][0]["payload"]["suppression_reason"]
        assert reason == f"stale_order_now_{order_now}"


# 5. After the last failed read the update does not vanish ---------------------------------


def _last_try(client: Any) -> None:
    client.tables["notification_outbox"][0]["attempts"] = 4  # next failure is the 5th


@pytest.mark.asyncio
async def test_order_unreadable_on_last_try_is_failed_with_a_reason_and_no_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.notifications.send_time_checks import SendCheckUnavailable

    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    _enqueue(client, "order_shipped", _payload())
    _last_try(client)

    def _boom(*_a: Any, **_k: Any) -> str:
        raise SendCheckUnavailable("blip")

    monkeypatch.setattr("app.services.notifications.dispatcher.stale_reason", _boom)
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "failed"
    assert row["payload"]["failure_reason"] == "order_status_unreadable"
    assert recorders["email"].sent == [] and recorders["whatsapp"].sent == []
    assert len(client.tables["notification_outbox"]) == 1


@pytest.mark.asyncio
async def test_stop_unreadable_on_last_try_with_a_true_message_queues_the_email_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    client.tables["orders"] = [{"id": ORDER_ID, "status": "shipped"}]
    _enqueue(client, "order_shipped", _payload())
    _last_try(client)
    monkeypatch.setattr(
        "app.services.notifications.dispatcher.stop_state", lambda *_a, **_k: "unreadable"
    )
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    rows = client.tables["notification_outbox"]
    assert recorders["whatsapp"].sent == []
    assert [r["channel"] for r in rows] == ["whatsapp", "email"]
    assert rows[0]["payload"]["suppression_reason"] == "whatsapp_stop_unreadable"


@pytest.mark.asyncio
async def test_stop_unreadable_on_last_try_with_an_outgrown_message_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    client.tables["orders"] = [{"id": ORDER_ID, "status": "delivered"}]
    _enqueue(client, "order_shipped", _payload())
    _last_try(client)
    monkeypatch.setattr(
        "app.services.notifications.dispatcher.stop_state", lambda *_a, **_k: "unreadable"
    )
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    rows = client.tables["notification_outbox"]
    assert len(rows) == 1
    assert rows[0]["payload"]["suppression_reason"] == "stale_order_now_delivered"
    assert recorders["email"].sent == []


@pytest.mark.asyncio
async def test_email_copy_that_cannot_be_queued_is_retried_not_lost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client()
    _enqueue(client, "order_shipped", _payload())
    monkeypatch.setattr(
        "app.services.notifications.dispatcher.NotificationDispatcher._enqueue_channel_fallback",
        lambda *_a, **_k: False,
    )
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "pending"
    assert row["attempts"] == 1
    assert not row["payload"].get("_suppressed")
    assert recorders["whatsapp"].sent == []


@pytest.mark.asyncio
async def test_email_copy_never_queued_by_the_last_try_is_failed_with_a_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client()
    _enqueue(client, "order_shipped", _payload())
    _last_try(client)
    monkeypatch.setattr(
        "app.services.notifications.dispatcher.NotificationDispatcher._enqueue_channel_fallback",
        lambda *_a, **_k: False,
    )
    dispatcher, _ = _dispatcher(client)
    await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "failed"
    assert row["payload"]["failure_reason"] == "email_copy_not_queued"


# 6. The shop-ships branch queues the email before the WhatsApp row ------------------------


def test_shop_ships_queues_the_email_before_whatsapp(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    monkeypatch.setattr(vendor_orders, "whatsapp_send_enabled", lambda: True)
    monkeypatch.setattr(vendor_orders, "courier_dispatch_owns_shipping", lambda _id: False)
    monkeypatch.setattr(
        vendor_orders, "_enqueue_status_notification", lambda *_a, **_k: order.append("email")
    )
    monkeypatch.setattr(
        vendor_orders, "emit_order_lifecycle", lambda *_a, **_k: order.append("whatsapp")
    )
    vendor_orders._queue_action_notices(
        SimpleNamespace(client=object()),
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        vendor_id=VENDOR_ID,
        from_status="processing",
        to_status="shipped",
        note="",
        fulfilment="delivery",
        refund_path=False,
    )
    assert order == ["email", "whatsapp"]
