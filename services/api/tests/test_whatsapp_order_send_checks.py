"""#2264 follow-ups: STOP before every send, handover code by reference, one email per change,
non-JSON provider errors, and dropping a message the order has outgrown."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import httpx
import pytest
from app.routers import admin_dispatch, vendor_orders
from app.services.dispatch import service as dispatch_service
from app.services.notifications.adapters.base import ChannelAdapter, FailureKind, OutboxMessage
from app.services.notifications.adapters.whatsapp import WhatsAppAdapter
from app.services.notifications.dispatcher import NotificationDispatcher
from tests.test_event_wiring import CUSTOMER_ID, ORDER_ID, VENDOR_ID, _FakeClient, _FakeTable
from tests.test_event_wiring import _outbox as _fake_outbox
from tests.test_notification_inventory import _Client, _enqueue, _Recorder

CODE = "482913"
STOPPED = {
    "id": "cust-1",
    "phone": "+260970000001",
    "locale": "en",
    "notif_prefs": {"whatsapp": True, "email": True},
    "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
    "whatsapp_stop_at": "2026-12-20T10:00:00+00:00",
}


def _payload(**extra: Any) -> dict[str, Any]:
    return {
        "order_id": ORDER_ID,
        "order_reference": "DDDDDDDD",
        "recipient_id": "cust-1",
        "tracking_info": "Courier: our rider.",
        "track_url": f"https://shop.example/en/account/orders/{ORDER_ID}",
        "review_url": f"https://shop.example/account/orders/{ORDER_ID}",
        **extra,
    }


def _dispatcher(client: _Client) -> tuple[NotificationDispatcher, dict[str, _Recorder]]:
    recorders = {c: _Recorder() for c in ("whatsapp", "sms", "email")}
    dispatcher = NotificationDispatcher(
        client,
        cast(dict[str, ChannelAdapter], recorders),
        channel_pace_seconds={},
        live_channels=None,
    )
    return dispatcher, recorders


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://shop.example")
    monkeypatch.setattr("app.services.notifications.dispatcher.whatsapp_configured", lambda: True)


def _fresh_client(profile: dict[str, Any] | None = None) -> _Client:
    client = _Client()
    client.tables["profiles"] = [copy.deepcopy(profile or STOPPED)]
    return client


# 1. STOP is read just before every send, retries included ---------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("attempts", [0, 2])
async def test_stop_holds_whatsapp_and_email_floor_sends_once(attempts: int) -> None:
    client = _fresh_client()
    _enqueue(client, "order_shipped", _payload())
    client.tables["notification_outbox"][0]["attempts"] = attempts
    dispatcher, recorders = _dispatcher(client)

    await dispatcher.run_batch()
    for index, row in enumerate(client.tables["notification_outbox"]):
        row.setdefault("id", f"fallback-{index}")
        row.setdefault("attempts", 0)
        row.setdefault("next_retry_at", None)
        row.setdefault("updated_at", f"v{index}")
    await dispatcher.run_batch()  # the email twin goes out
    await dispatcher.run_batch()  # and a further pass must not queue another

    assert recorders["whatsapp"].sent == []
    assert [m.template for m in recorders["email"].sent] == ["order_shipped"]
    held = client.tables["notification_outbox"][0]
    assert held["payload"]["suppression_reason"] == "whatsapp_stopped"


@pytest.mark.asyncio
async def test_start_after_stop_sends_on_whatsapp_again() -> None:
    profile = {**STOPPED, "whatsapp_opt_in_at": "2026-12-25T08:00:00+00:00"}
    client = _fresh_client(profile)
    _enqueue(client, "order_shipped", _payload())
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    assert [m.template for m in recorders["whatsapp"].sent] == ["order_shipped"]
    assert recorders["email"].sent == []


# 2. Handover code: a reference is stored, the buyer still gets the code -------------------


def _shipped_row_from_courier_pickup() -> dict[str, Any]:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    client.tables["orders"].rows.append(
        {"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID}
    )
    service = SimpleNamespace(client=client)
    view = {"handover_code": CODE, "courier_name": "Rider One"}
    with (
        patch.object(
            admin_dispatch, "fetch_dispatch", return_value=SimpleNamespace(order_id=ORDER_ID)
        ),
        patch.object(dispatch_service, "party_dispatch_view", return_value=view),
        patch.object(
            dispatch_service, "order_owner_and_vendor", return_value=(CUSTOMER_ID, VENDOR_ID)
        ),
    ):
        admin_dispatch._emit_shipped_best_effort(service, "disp-1")
    rows = [r for r in _fake_outbox(client) if r.get("template") == "order_shipped"]
    assert rows
    return rows[0]


def test_courier_message_row_holds_no_handover_code() -> None:
    row = _shipped_row_from_courier_pickup()
    assert CODE not in json.dumps(row)


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", "email"])
async def test_buyer_still_gets_the_code_and_the_row_stays_clean(channel: str) -> None:
    stored = _shipped_row_from_courier_pickup()["payload"]
    profile = {**STOPPED, "whatsapp_stop_at": None}
    if channel == "email":
        profile["notif_prefs"] = {"whatsapp": False, "email": True}
    client = _fresh_client(profile)
    _enqueue(client, "order_shipped", {**stored, "recipient_id": "cust-1", "order_id": ORDER_ID})
    dispatcher, recorders = _dispatcher(client)
    view = {"handover_code": CODE, "courier_name": "Rider One"}
    with patch.object(dispatch_service, "party_dispatch_view", return_value=view):
        await dispatcher.run_batch()

    sent = recorders[channel].sent
    assert len(sent) == 1
    assert CODE in sent[0].payload["tracking_info"]
    assert CODE not in json.dumps(client.tables["notification_outbox"])


@pytest.mark.asyncio
async def test_code_no_longer_valid_drops_the_message_with_a_reason() -> None:
    stored = _shipped_row_from_courier_pickup()["payload"]
    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    _enqueue(client, "order_shipped", {**stored, "recipient_id": "cust-1", "order_id": ORDER_ID})
    dispatcher, recorders = _dispatcher(client)
    with patch.object(
        dispatch_service, "party_dispatch_view", return_value={"handover_code": None}
    ):
        await dispatcher.run_batch()
    assert recorders["whatsapp"].sent == []
    assert client.tables["notification_outbox"][0]["payload"]["suppression_reason"]


# 3. One email per change for confirmed and cancelled -------------------------------------


@pytest.mark.parametrize("to_status", ["confirmed", "cancelled"])
def test_confirmed_and_cancelled_queue_no_second_status_row(to_status: str) -> None:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    service = SimpleNamespace(client=client)
    vendor_orders._queue_action_notices(
        service,
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        vendor_id=VENDOR_ID,
        from_status="placed",
        to_status=to_status,
        note="",
        fulfilment="delivery",
        refund_path=False,
    )
    assert [r for r in _fake_outbox(client) if r.get("template") == "order_status_changed"] == []


def test_other_status_changes_still_queue_the_status_row() -> None:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    service = SimpleNamespace(client=client)
    vendor_orders._queue_action_notices(
        service,
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        vendor_id=VENDOR_ID,
        from_status="confirmed",
        to_status="processing",
        note="",
        fulfilment="delivery",
        refund_path=False,
    )
    assert (
        len([r for r in _fake_outbox(client) if r.get("template") == "order_status_changed"]) == 1
    )


# 4. A provider error that is not JSON is a normal failure ---------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "kind"),
    [
        (503, b"<html>Bad gateway</html>", FailureKind.RETRYABLE),
        (503, b"", FailureKind.RETRYABLE),
        (400, b"not json", FailureKind.PERMANENT),
    ],
)
async def test_non_json_error_reply_is_a_failure_not_an_exception(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, kind: FailureKind
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "+260970000001")
    transport = httpx.MockTransport(lambda _request: httpx.Response(status, content=body))
    adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=transport))
    message = OutboxMessage(
        id="o1",
        dedupe_key="order_confirmed:ord:whatsapp",
        channel="whatsapp",
        template="order_confirmed",
        payload={
            "to": "+260970000001",
            "locale": "en",
            "order_reference": "DDDDDDDD",
            "total_ngwee": 5000,
            "track_url": "https://shop.example/en/account/orders/x",
        },
    )
    result = await adapter.send(message)
    assert result.success is False
    assert result.failure_kind == kind


# 6. A message the order has outgrown is dropped; a late but true one goes out -------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("template", "order_status", "goes_out"),
    [
        ("order_shipped", "delivered", False),
        ("order_shipped", "cancelled", False),
        ("order_shipped", "shipped", True),
        ("order_confirmed", "shipped", True),
        ("order_confirmed", "cancelled", False),
        ("order_cancelled", "confirmed", False),
        ("order_cancelled", "cancelled", True),
        ("order_delivered", "completed", True),
        ("order_delivered", "cancelled", False),
        ("order_ready_pickup", "completed", False),
        ("vendor_new_order", "cancelled", False),
    ],
)
async def test_stale_message_dropped_and_late_true_message_sent(
    template: str, order_status: str, goes_out: bool
) -> None:
    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    client.tables["orders"] = [{"id": ORDER_ID, "status": order_status}]
    payload = _payload()
    if template == "order_ready_pickup":
        payload["pickup_details"] = "Your pickup PIN is in your Convergeo order page."
    _enqueue(client, template, payload)
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()
    assert bool(recorders["whatsapp"].sent) is goes_out
    row = client.tables["notification_outbox"][0]
    if not goes_out:
        assert row["payload"]["suppression_reason"] == f"stale_order_now_{order_status}"
        assert recorders["email"].sent == []


# 7. The delivered email is queued before the WhatsApp row ----------------------------------


def test_delivered_email_is_queued_before_the_whatsapp_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.notifications import lifecycle

    order: list[str] = []
    monkeypatch.setattr(lifecycle, "order_delivered_email_enabled", lambda: True)
    monkeypatch.setattr(lifecycle, "_service_client", lambda client: client)
    monkeypatch.setattr(
        lifecycle, "enqueue_delivered_email", lambda *_args, **_kw: order.append("email")
    )
    monkeypatch.setattr(
        lifecycle, "_emit_order_event", lambda *_args, **_kw: order.append("whatsapp")
    )
    lifecycle.notify_order_transition(ORDER_ID, "delivered", client=object())
    assert order == ["email", "whatsapp"]


@pytest.mark.asyncio
async def test_failed_code_lookup_keeps_the_message_pending_not_dropped() -> None:
    stored = _shipped_row_from_courier_pickup()["payload"]
    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    _enqueue(client, "order_shipped", {**stored, "recipient_id": "cust-1", "order_id": ORDER_ID})
    dispatcher, recorders = _dispatcher(client)
    view = {"handover_code": None, "handover_code_lookup_failed": True}
    with patch.object(dispatch_service, "party_dispatch_view", return_value=view):
        await dispatcher.run_batch()
    row = client.tables["notification_outbox"][0]
    assert recorders["whatsapp"].sent == []
    assert not row["payload"].get("_suppressed")
    assert row["status"] == "pending"


@pytest.mark.asyncio
@pytest.mark.parametrize("lookup", ["stop_state", "stale_reason"])
async def test_a_database_blip_before_send_keeps_the_row_pending(
    monkeypatch: pytest.MonkeyPatch, lookup: str
) -> None:
    from app.services.notifications.send_time_checks import SendCheckUnavailable

    client = _fresh_client({**STOPPED, "whatsapp_stop_at": None})
    _enqueue(client, "order_shipped", _payload())
    if lookup == "stop_state":
        monkeypatch.setattr(
            "app.services.notifications.dispatcher.stop_state", lambda *_a, **_k: "unreadable"
        )
    else:

        def _boom(*_args: Any, **_kwargs: Any) -> str:
            raise SendCheckUnavailable("blip")

        monkeypatch.setattr("app.services.notifications.dispatcher.stale_reason", _boom)
    dispatcher, recorders = _dispatcher(client)
    await dispatcher.run_batch()

    assert recorders["whatsapp"].sent == []
    assert recorders["email"].sent == []
    row = client.tables["notification_outbox"][0]
    assert row["status"] == "pending"
    assert not row["payload"].get("_suppressed")


@pytest.mark.parametrize(
    "module", ["app.routers.webhooks_whatsapp", "app.services.whatsapp_consent"]
)
def test_modules_import_first_in_a_fresh_interpreter(module: str) -> None:
    """The container smoke imports the webhook module first; an import loop must not break it."""
    import subprocess
    import sys

    done = subprocess.run(
        [sys.executable, "-I", "-c", f"import {module}"],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(__import__("pathlib").Path(__file__).resolve().parents[1]),
        env={**__import__("os").environ, "PYTHONPATH": "."},
    )
    assert done.returncode == 0, done.stderr[-400:]
