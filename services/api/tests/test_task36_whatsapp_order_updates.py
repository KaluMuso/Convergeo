"""Task 36 — WhatsApp order lifecycle gaps (shop ship, delivered, cancelled copy)."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import pytest
from app.routers import vendor_orders
from app.services.dispatch import service as dispatch_service
from app.services.logistics import alerts
from app.services.notifications import lifecycle
from app.services.notifications.adapters.base import (
    ChannelAdapter,
    FailureKind,
    OutboxMessage,
    SendResult,
)
from app.services.notifications.dispatcher import NotificationDispatcher
from app.services.notifications.templates.whatsapp import render_whatsapp_template
from app.services.notifications.whatsapp_guard import whatsapp_send_enabled
from app.services.orders.events import emit_order_lifecycle
from tests.test_event_wiring import (
    CUSTOMER_ID,
    ORDER_ID,
    VENDOR_ID,
    _FakeClient,
    _FakeTable,
    _outbox,
)
from tests.test_notification_inventory import _Client, _enqueue, _Recorder


class _PermanentWhatsappFailure(_Recorder):
    async def send(self, message: OutboxMessage) -> SendResult:
        if message.channel == "whatsapp":
            return SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="provider refused",
                reason="meta_refused",
            )
        return await super().send(message)


def _rows_for_dispatch(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prepared = copy.deepcopy(rows)
    for index, row in enumerate(prepared):
        row.setdefault("status", "pending")
        row.setdefault("attempts", 0)
        row.setdefault("next_retry_at", None)
        row.setdefault("updated_at", f"v{index}")
    return prepared


def _shop_ship_outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    wrapped = _service()
    with patch.object(vendor_orders, "courier_dispatch_owns_shipping", return_value=False):
        vendor_orders._queue_action_notices(
            wrapped,
            order_id=ORDER_ID,
            customer_id=CUSTOMER_ID,
            vendor_id=VENDOR_ID,
            from_status="processing",
            to_status="shipped",
            note="On the way",
            fulfilment="delivery",
            refund_path=False,
        )
    return copy.deepcopy(_outbox(wrapped.client))


@pytest.fixture(autouse=True)
def _site(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://shop.example")


def _service(order_id: str = ORDER_ID) -> SimpleNamespace:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    client.tables["order_items"] = _FakeTable()
    client.tables["orders"].rows.append(
        {
            "id": order_id,
            "customer_id": CUSTOMER_ID,
            "vendor_id": VENDOR_ID,
            "fulfilment": "delivery",
        }
    )
    client.tables["order_items"].rows.append(
        {"order_id": order_id, "qty": 1, "unit_price_ngwee": 5000}
    )
    return SimpleNamespace(client=client)


def _whatsapp_rows(client: _FakeClient) -> list[dict[str, Any]]:
    return [r for r in _outbox(client) if r.get("channel") == "whatsapp"]


def test_shop_own_delivery_queues_one_order_shipped_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    wrapped = _service()
    with patch.object(vendor_orders, "courier_dispatch_owns_shipping", return_value=False):
        vendor_orders._queue_action_notices(
            wrapped,
            order_id=ORDER_ID,
            customer_id=CUSTOMER_ID,
            vendor_id=VENDOR_ID,
            from_status="processing",
            to_status="shipped",
            note="On the way",
            fulfilment="delivery",
            refund_path=False,
        )
    rows = _whatsapp_rows(wrapped.client)
    assert len(rows) == 1
    assert rows[0]["template"] == "order_shipped"
    assert rows[0]["payload"]["tracking_info"] == "The shop is bringing your order"
    assert rows[0]["payload"]["whatsapp_only"] is True
    assert "track_url" in rows[0]["payload"]
    assert all(r["template"] != "order_status_changed" for r in rows)
    email_rows = [r for r in _outbox(wrapped.client) if r.get("channel") == "email"]
    assert len(email_rows) == 1
    assert email_rows[0]["template"] == "order_status_changed"
    assert email_rows[0]["payload"]["to_status"] == "shipped"


def test_shop_self_delivery_queues_email_when_whatsapp_lifecycle_raises(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    wrapped = _service()
    db_error = RuntimeError("timeout on notification_outbox insert")
    with (
        patch.object(vendor_orders, "courier_dispatch_owns_shipping", return_value=False),
        patch.object(vendor_orders, "emit_order_lifecycle", side_effect=db_error),
        caplog.at_level("ERROR"),
    ):
        vendor_orders._queue_action_notices(
            wrapped,
            order_id=ORDER_ID,
            customer_id=CUSTOMER_ID,
            vendor_id=VENDOR_ID,
            from_status="processing",
            to_status="shipped",
            note="On the way",
            fulfilment="delivery",
            refund_path=False,
        )
    assert len(_whatsapp_rows(wrapped.client)) == 0
    email_rows = [r for r in _outbox(wrapped.client) if r.get("channel") == "email"]
    assert len(email_rows) == 1
    assert email_rows[0]["template"] == "order_status_changed"
    assert email_rows[0]["payload"]["to_status"] == "shipped"
    alerts = [r for r in caplog.records if getattr(r, "alert", None)]
    assert [r.alert for r in alerts] == ["vendor_order_shop_ship_whatsapp_not_queued"]  # type: ignore[attr-defined]
    assert "notification_outbox" not in caplog.text
    assert "+260" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario",
    [
        "whatsapp_works",
        "whatsapp_pref_false",
        "no_whatsapp_opt_in",
        "not_on_allowlist",
        "meta_refused",
    ],
)
async def test_shop_self_delivery_dispatches_exactly_one_email(
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
) -> None:
    monkeypatch.setattr(
        "app.services.notifications.dispatcher.whatsapp_configured",
        lambda: True,
    )
    rows = _shop_ship_outbox(monkeypatch)
    whatsapp_rows = [r for r in rows if r.get("channel") == "whatsapp"]
    assert any(r.get("payload", {}).get("whatsapp_only") for r in whatsapp_rows)

    client = _Client()
    profile: dict[str, Any] = {
        "id": CUSTOMER_ID,
        "phone": "+260970000001",
        "locale": "en",
        "notif_prefs": {"whatsapp": True, "sms": True, "email": True},
        "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
    }
    recorders: dict[str, _Recorder] = {
        "whatsapp": _Recorder(),
        "sms": _Recorder(),
        "email": _Recorder(),
    }
    if scenario == "whatsapp_pref_false":
        profile["notif_prefs"] = {"whatsapp": False, "sms": False, "email": True}
    elif scenario == "no_whatsapp_opt_in":
        profile.pop("whatsapp_opt_in_at", None)
        client.tables.setdefault("feature_flags", [])
        client.tables["feature_flags"] = [{"flag": "whatsapp_opt_in_required", "enabled": True}]
    elif scenario in ("not_on_allowlist", "meta_refused"):
        recorders["whatsapp"] = _PermanentWhatsappFailure()
        if scenario == "not_on_allowlist":
            monkeypatch.setattr(
                "app.services.notifications.adapters.whatsapp.whatsapp_recipient_allowed",
                lambda _phone: False,
            )

    client.tables["profiles"] = [profile]
    client.tables["notification_outbox"] = _rows_for_dispatch(rows)
    client.auth.admin.get_user_by_id = lambda uid: SimpleNamespace(
        user=SimpleNamespace(email=f"{uid}@example.com")
    )
    dispatcher = NotificationDispatcher(
        client,
        cast(dict[str, ChannelAdapter], recorders),
        channel_pace_seconds={},
        live_channels=frozenset({"whatsapp", "email"}),
    )
    await dispatcher.run_batch()

    assert len(recorders["email"].sent) == 1
    assert recorders["email"].sent[0].template == "order_status_changed"
    if scenario == "whatsapp_works":
        assert len(recorders["whatsapp"].sent) == 1
        assert recorders["whatsapp"].sent[0].template == "order_shipped"
    else:
        assert len(recorders["whatsapp"].sent) == 0


def test_courier_dispatch_path_still_uses_status_changed_whatsapp() -> None:
    wrapped = _service()
    with patch.object(vendor_orders, "courier_dispatch_owns_shipping", return_value=True):
        vendor_orders._queue_action_notices(
            wrapped,
            order_id=ORDER_ID,
            customer_id=CUSTOMER_ID,
            vendor_id=VENDOR_ID,
            from_status="processing",
            to_status="shipped",
            note="Handed to rider",
            fulfilment="delivery",
            refund_path=False,
        )
    rows = _whatsapp_rows(wrapped.client)
    assert len(rows) == 1
    assert rows[0]["template"] == "order_status_changed"
    assert rows[0]["dedupe_key"] == f"order-status-changed:{ORDER_ID}:shipped:whatsapp"


def test_shop_ship_and_courier_emit_share_one_order_shipped_row() -> None:
    client = _FakeClient()
    client.tables["vendors"].rows.append({"id": VENDOR_ID, "owner_user_id": "owner-1"})
    wrapped = SimpleNamespace(client=client)
    with patch.object(vendor_orders, "courier_dispatch_owns_shipping", return_value=False):
        vendor_orders._queue_action_notices(
            wrapped,
            order_id=ORDER_ID,
            customer_id=CUSTOMER_ID,
            vendor_id=VENDOR_ID,
            from_status="processing",
            to_status="shipped",
            note="",
            fulfilment="delivery",
            refund_path=False,
        )
    emit_order_lifecycle(
        client,
        event="order_shipped",
        order_row={"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID},
        extra={"tracking_info": "Courier: Example rider."},
    )
    shipped = [r for r in _outbox(client) if r.get("template") == "order_shipped"]
    assert len(shipped) == 1


def test_delivered_transition_and_sla_watch_queue_one_whatsapp_row() -> None:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    client.tables["order_items"] = _FakeTable()
    client.tables["order_events"] = _FakeTable()
    client.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "customer_id": CUSTOMER_ID,
            "vendor_id": VENDOR_ID,
            "delivery_fee_ngwee": 0,
        }
    )
    client.tables["order_items"].rows.append(
        {"order_id": ORDER_ID, "qty": 1, "unit_price_ngwee": 1000}
    )
    client.tables["order_events"].rows.append(
        {"order_id": ORDER_ID, "to_status": "delivered", "created_at": "2026-12-25T12:00:00+00:00"}
    )
    emit_order_lifecycle(
        client,
        event="order_delivered",
        order_row={"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID},
        extra={"review_url": f"https://shop.example/account/orders/{ORDER_ID}"},
    )
    lifecycle.notify_order_transition(ORDER_ID, "delivered", client=client)
    delivered = [r for r in _whatsapp_rows(client) if r["template"] == "order_delivered"]
    assert len(delivered) == 1


def test_repeating_shipped_or_delivered_does_not_double_whatsapp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    wrapped = _service()
    with patch.object(vendor_orders, "courier_dispatch_owns_shipping", return_value=False):
        for _ in range(2):
            vendor_orders._queue_action_notices(
                wrapped,
                order_id=ORDER_ID,
                customer_id=CUSTOMER_ID,
                vendor_id=VENDOR_ID,
                from_status="processing",
                to_status="shipped",
                note="",
                fulfilment="delivery",
                refund_path=False,
            )
    assert len(_whatsapp_rows(wrapped.client)) == 1

    client = wrapped.client
    for _ in range(2):
        emit_order_lifecycle(
            client,
            event="order_delivered",
            order_row={"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID},
            extra={"review_url": f"https://shop.example/account/orders/{ORDER_ID}"},
        )
    assert len([r for r in _whatsapp_rows(client) if r["template"] == "order_delivered"]) == 1


@pytest.mark.asyncio
async def test_stop_customer_gets_no_whatsapp_for_task36_templates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setattr(
        "app.services.notifications.dispatcher.whatsapp_configured",
        lambda: True,
    )

    async def _dispatch_for_prefs(whatsapp_pref: bool) -> list[str]:
        client = _Client()
        client.tables["profiles"] = [
            {
                "id": CUSTOMER_ID,
                "phone": "+260970000001",
                "locale": "en",
                "notif_prefs": {"whatsapp": whatsapp_pref},
                "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
                "whatsapp_stop_at": "2026-12-20T10:00:00+00:00",
            },
        ]
        payload_base = {
            "order_id": ORDER_ID,
            "order_reference": "DDDDDDDD",
            "recipient_id": CUSTOMER_ID,
            "tracking_info": "The shop is bringing your order",
            "track_url": f"https://shop.example/en/account/orders/{ORDER_ID}",
            "review_url": f"https://shop.example/account/orders/{ORDER_ID}",
        }
        for template in ("order_shipped", "order_delivered", "order_cancelled"):
            _enqueue(client, template, dict(payload_base))
        recorders = {channel: _Recorder() for channel in ("whatsapp", "sms", "email")}
        dispatcher = NotificationDispatcher(
            client,
            cast(dict[str, ChannelAdapter], recorders),
            channel_pace_seconds={},
            live_channels=None,
        )
        await dispatcher.run_batch()
        return [str(m.template) for m in recorders["whatsapp"].sent]

    # The profile holds a STOP newer than its opt-in, so nothing goes out on WhatsApp whatever
    # the channel preference says (the order messages reach the person by email instead).
    assert await _dispatch_for_prefs(True) == []
    assert await _dispatch_for_prefs(False) == []


@pytest.mark.asyncio
async def test_send_switch_off_does_not_place_a_cloud_api_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    from app.services.notifications.adapters.base import FailureKind, OutboxMessage
    from app.services.notifications.adapters.whatsapp import WhatsAppAdapter

    monkeypatch.delenv("WHATSAPP_SEND_ENABLED", raising=False)
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    assert whatsapp_send_enabled() is False
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    message = OutboxMessage(
        id="row-1",
        dedupe_key=f"order_shipped:{ORDER_ID}:whatsapp",
        channel="whatsapp",
        template="order_shipped",
        payload={
            "to": "+260970000001",
            "locale": "en",
            "order_reference": "DDDDDDDD",
            "tracking_info": "The shop is bringing your order",
            "track_url": f"https://shop.example/en/account/orders/{ORDER_ID}",
        },
    )
    result = await adapter.send(message)
    assert result.success is False
    assert result.failure_kind is FailureKind.PERMANENT
    assert calls == []


def test_cancelled_whatsapp_default_has_no_refund_promise() -> None:
    mapped = render_whatsapp_template(
        "order_cancelled",
        {
            "to": "+260970000001",
            "order_reference": "ABCD1234",
        },
    )
    body = " ".join(mapped.body_parameters)
    assert "refund" not in body.lower()
    assert "Open My orders to see what happens next with your payment." in body


def test_cancelled_from_lifecycle_uses_template_fallback() -> None:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    client.tables["orders"].rows.append(
        {"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID}
    )
    lifecycle.notify_order_transition(ORDER_ID, "cancelled", client=client)
    [row] = _whatsapp_rows(client)
    assert row["template"] == "order_cancelled"
    rendered = render_whatsapp_template(row["template"], {**row["payload"], "to": "+260970000001"})
    assert "refund" not in " ".join(rendered.body_parameters).lower()


def test_sla_watch_backstop_dedupes_after_transition_path(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _FakeClient()
    monkeypatch.setattr(
        alerts,
        "_recent_orders",
        lambda status: (
            [
                {
                    "id": ORDER_ID,
                    "customer_id": CUSTOMER_ID,
                    "vendor_id": VENDOR_ID,
                }
            ]
            if status == "delivered"
            else []
        ),
    )
    monkeypatch.setattr(alerts, "list_unconfirmed_vendor_orders", lambda: [])
    monkeypatch.setattr(dispatch_service, "is_courier_dispatch_enabled", lambda: False)
    monkeypatch.setattr(alerts, "alert_recipients", lambda: [])
    emit_order_lifecycle(
        client,
        event="order_delivered",
        order_row={"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID},
        extra={"review_url": f"https://shop.example/account/orders/{ORDER_ID}"},
    )
    alerts.run_sla_watch(client)
    alerts.run_sla_watch(client)
    assert len([r for r in _whatsapp_rows(client) if r["template"] == "order_delivered"]) == 1