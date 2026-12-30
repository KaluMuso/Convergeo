"""#2275 review round 3: a lost email never takes the WhatsApp row with it, and a pickup or
courier message whose code cannot be read still reaches the buyer."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.routers import vendor_orders
from app.services.notifications.adapters.base import FailureKind, SendResult
from app.services.notifications.dispatcher import NotificationDispatcher
from app.services.pickup.notify import PinResolveTransientError
from tests.test_event_wiring import CUSTOMER_ID, ORDER_ID, VENDOR_ID
from tests.test_notification_inventory import _enqueue
from tests.test_whatsapp_order_send_checks import STOPPED, _dispatcher, _fresh_client, _payload

CLEAR = {**STOPPED, "whatsapp_stop_at": None}


def _ship_notices(monkeypatch: pytest.MonkeyPatch, email_fails: bool) -> list[dict[str, Any]]:
    lifecycle_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(vendor_orders, "whatsapp_send_enabled", lambda: True)
    monkeypatch.setattr(vendor_orders, "courier_dispatch_owns_shipping", lambda _id: False)

    def _email(*_a: Any, **_k: Any) -> None:
        if email_fails:
            raise RuntimeError("insert refused")

    monkeypatch.setattr(vendor_orders, "_enqueue_status_notification", _email)
    monkeypatch.setattr(
        vendor_orders, "emit_order_lifecycle", lambda *_a, **kw: lifecycle_calls.append(kw)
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
    return lifecycle_calls


def test_shop_ships_email_failure_still_queues_whatsapp_with_its_own_email_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (call,) = _ship_notices(monkeypatch, email_fails=True)
    assert "whatsapp_only" not in call["extra"]


def test_shop_ships_email_ok_keeps_whatsapp_only(monkeypatch: pytest.MonkeyPatch) -> None:
    (call,) = _ship_notices(monkeypatch, email_fails=False)
    assert call["extra"]["whatsapp_only"] is True


# --- A code that cannot be read on the last try ------------------------------------------


def _pickup_payload() -> dict[str, Any]:
    return _payload(pickup_details="Your pickup PIN is in your Convergeo order page.")


def _boom(*_a: Any, **_k: Any) -> Any:
    raise PinResolveTransientError("blip")


@pytest.mark.asyncio
async def test_pickup_code_unreadable_on_last_try_sends_the_plain_email_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client(CLEAR)
    client.tables["orders"] = [{"id": ORDER_ID, "status": "ready"}]
    _enqueue(client, "order_ready_pickup", _pickup_payload())
    client.tables["notification_outbox"][0]["attempts"] = 4
    monkeypatch.setattr("app.services.notifications.dispatcher.resolve_pickup_secrets", _boom)
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    rows = client.tables["notification_outbox"]
    assert recorders["whatsapp"].sent == []
    assert [r["channel"] for r in rows] == ["whatsapp", "email"]
    assert rows[0]["payload"]["suppression_reason"] == "whatsapp_code_unreadable"


@pytest.mark.asyncio
async def test_pickup_code_unreadable_for_an_outgrown_order_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client(CLEAR)
    client.tables["orders"] = [{"id": ORDER_ID, "status": "completed"}]
    _enqueue(client, "order_ready_pickup", _pickup_payload())
    client.tables["notification_outbox"][0]["attempts"] = 4
    monkeypatch.setattr("app.services.notifications.dispatcher.resolve_pickup_secrets", _boom)
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    rows = client.tables["notification_outbox"]
    assert len(rows) == 1 and recorders["email"].sent == []
    assert rows[0]["payload"]["suppression_reason"] == "stale_order_now_completed"


@pytest.mark.asyncio
async def test_code_unreadable_and_copy_not_queueable_is_failed_with_a_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client(CLEAR)
    client.tables["orders"] = [{"id": ORDER_ID, "status": "ready"}]
    _enqueue(client, "order_ready_pickup", _pickup_payload())
    client.tables["notification_outbox"][0]["attempts"] = 4
    monkeypatch.setattr("app.services.notifications.dispatcher.resolve_pickup_secrets", _boom)
    monkeypatch.setattr(
        NotificationDispatcher, "_enqueue_channel_fallback", lambda *_a, **_k: False
    )
    dispatcher, _ = _dispatcher(client)
    await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "failed"
    assert row["payload"]["failure_reason"] == "email_copy_not_queued"


@pytest.mark.asyncio
async def test_code_unreadable_before_the_last_try_stays_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client(CLEAR)
    _enqueue(client, "order_ready_pickup", _pickup_payload())
    monkeypatch.setattr("app.services.notifications.dispatcher.resolve_pickup_secrets", _boom)
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "pending" and row["attempts"] == 1
    assert recorders["email"].sent == []


# --- A permanent WhatsApp failure whose email copy cannot be queued ----------------------


@pytest.mark.asyncio
async def test_permanent_failure_with_no_email_copy_is_failed_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _fresh_client(CLEAR)
    client.tables["orders"] = [{"id": ORDER_ID, "status": "shipped"}]
    _enqueue(client, "order_shipped", _payload())
    dispatcher, recorders = _dispatcher(client)
    key = client.tables["notification_outbox"][0]["dedupe_key"]
    recorders["whatsapp"].failures[key] = SendResult(
        success=False, failure_kind=FailureKind.PERMANENT, message="rejected"
    )
    monkeypatch.setattr(
        NotificationDispatcher, "_enqueue_channel_fallback", lambda *_a, **_k: False
    )
    await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "failed"
    assert row["payload"]["failure_reason"] == "email_copy_not_queued"


# --- The plain email carries no code reference and promises no PIN ------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("template", ["order_ready_pickup", "order_shipped"])
async def test_plain_email_copy_has_no_code_reference_and_no_pin_promise(
    monkeypatch: pytest.MonkeyPatch, template: str
) -> None:
    from app.services.dispatch.notify import HANDOVER_REF_KEY
    from app.services.pickup.notify import PIN_REF_KEY

    client = _fresh_client(CLEAR)
    client.tables["orders"] = [
        {"id": ORDER_ID, "status": "ready" if "pickup" in template else "shipped"}
    ]
    payload = _pickup_payload() if template == "order_ready_pickup" else _payload()
    payload[PIN_REF_KEY] = "ref-1"
    payload[HANDOVER_REF_KEY] = "ref-2"
    _enqueue(client, template, payload)
    client.tables["notification_outbox"][0]["attempts"] = 4
    monkeypatch.setattr("app.services.notifications.dispatcher.resolve_pickup_secrets", _boom)
    dispatcher, _ = _dispatcher(client)
    await dispatcher.run_batch()
    email = client.tables["notification_outbox"][1]
    assert email["channel"] == "email"
    assert PIN_REF_KEY not in email["payload"] and HANDOVER_REF_KEY not in email["payload"]
    assert "PIN" not in str(email["payload"].get("pickup_details", ""))
    assert "code" not in str(email["payload"].get("pickup_details", "")).lower()
