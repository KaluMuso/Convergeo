"""Vendor app order alerts: flag, message privacy, sending, retries, revoking.

The push service is always a fake or ``httpx.MockTransport``: nothing is sent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from app.services.notifications import vendor_push as vp
from tests.test_notifications_center import Store

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
OWNER = "33333333-3333-4333-8333-333333333333"
VENDOR = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ORDER = "c2000000-0000-4000-8000-000000000001"
TOKEN = "ExponentPushToken[fake-device-one]"


class PushStore(Store):
    def __init__(self) -> None:
        super().__init__()
        self.enqueue_calls = 0

    def rpc(self, name: str, _params: dict[str, Any]) -> MagicMock:
        assert name == "vendor_order_push_enqueue"
        self.enqueue_calls += 1
        return MagicMock(execute=lambda: MagicMock(data=0))


class FakeTransport:
    def __init__(self, *results: Any, receipts: dict[str, Any] | None = None) -> None:
        self.results = list(results)
        self.sent: list[list[dict[str, Any]]] = []
        self.receipt_map = receipts or {}

    async def send(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.sent.append(messages)
        result = self.results.pop(0) if self.results else None
        if isinstance(result, Exception):
            raise result
        return result or [{"status": "ok", "id": f"ticket-{i}"} for i in range(len(messages))]

    async def receipts(self, ticket_ids: list[str]) -> dict[str, dict[str, Any]]:
        return {i: self.receipt_map[i] for i in ticket_ids if i in self.receipt_map}


def _delivery(n: int = 1, **extra: Any) -> dict[str, Any]:
    return {
        "id": f"push-{n}",
        "order_id": ORDER,
        "device_token_id": f"device-{n}",
        "kind": "new_order",
        "status": "pending",
        "attempts": 0,
        "created_at": (NOW - timedelta(minutes=1)).isoformat(),
        "next_attempt_at": (NOW - timedelta(seconds=1)).isoformat(),
        "receipt_checked_at": None,
        "sent_at": None,
        "ticket_id": None,
        **extra,
    }


def _device(n: int = 1, **extra: Any) -> dict[str, Any]:
    return {
        "id": f"device-{n}",
        "token": TOKEN if n == 1 else f"ExponentPushToken[fake-device-{n}]",
        "user_id": OWNER,
        "vendor_id": VENDOR,
        "revoked_at": None,
        "last_seen_at": (NOW - timedelta(days=1)).isoformat(),
        **extra,
    }


def _store(*, devices: int = 1, flag: bool = True, locale: str = "en") -> PushStore:
    st = PushStore()
    st.table("feature_flags").rows.append({"flag": "vendor_order_push", "enabled": flag})
    st.table("orders").rows.append(
        {"id": ORDER, "status": "placed", "vendor_id": VENDOR, "customer_id": "buyer"}
    )
    st.table("vendors").rows.append({"id": VENDOR, "owner_user_id": OWNER})
    st.table("profiles").rows.append({"id": OWNER, "locale": locale})
    for n in range(1, devices + 1):
        st.table("device_tokens").rows.append(_device(n))
        st.table("vendor_push_deliveries").rows.append(_delivery(n))
    return st


def _row(st: PushStore, n: int = 1) -> dict[str, Any]:
    return st.table("vendor_push_deliveries").rows[n - 1]


async def _run(st: PushStore, transport: FakeTransport, now: datetime = NOW) -> vp.VendorPushStats:
    return await vp.run_vendor_push_batch(st, transport=transport, now=now)


async def test_flag_off_queues_and_sends_nothing() -> None:
    st, transport = _store(flag=False), FakeTransport()
    stats = await _run(st, transport)
    assert stats.reason == "flag_off"
    assert st.enqueue_calls == 0 and transport.sent == []
    assert _row(st)["status"] == "pending"


async def test_sends_a_high_priority_alert_that_opens_the_order() -> None:
    st, transport = _store(), FakeTransport()
    stats = await _run(st, transport)
    assert stats.sent == 1 and st.enqueue_calls == 1
    assert transport.sent == [
        [
            {
                "to": TOKEN,
                "title": "New order",
                "body": "Open the app to accept it.",
                "data": {"orderId": ORDER},
                "channelId": "new-orders",
                "priority": "high",
                "sound": "default",
                "ttl": 21600,
            }
        ]
    ]
    assert _row(st)["status"] == "sent" and _row(st)["ticket_id"] == "ticket-0"

    await _run(st, transport)
    assert len(transport.sent) == 1  # once only


@pytest.mark.parametrize("kind", ["new_order", "accept_reminder"])
@pytest.mark.parametrize("locale", ["en", "fr", "zh", "bem", "nya", None])
def test_text_is_fixed_so_a_locked_screen_shows_no_buyer_details(
    kind: str, locale: str | None
) -> None:
    message = vp.build_message(token=TOKEN, order_id=ORDER, kind=kind, locale=locale)
    expected = vp.MESSAGES[kind].get(locale or "en", vp.MESSAGES[kind]["en"])
    assert (message["title"], message["body"]) == expected
    assert message["data"] == {"orderId": ORDER}
    assert "{" not in message["title"] + message["body"]


@pytest.mark.parametrize(
    ("table", "change", "reason"),
    [
        ("orders", {"status": "confirmed"}, "order_moved_on"),
        ("orders", {"status": "cancelled"}, "order_moved_on"),
        ("device_tokens", {"revoked_at": NOW.isoformat()}, "device_gone"),
        ("device_tokens", {"user_id": "someone-else"}, "device_gone"),
        ("device_tokens", {"vendor_id": "another-shop"}, "device_gone"),
        ("device_tokens", {"last_seen_at": (NOW - timedelta(days=15)).isoformat()}, "device_gone"),
        ("vendor_push_deliveries", {"created_at": (NOW - timedelta(hours=7)).isoformat()}, "stale"),
    ],
)
async def test_skips_what_is_no_longer_worth_sending(
    table: str, change: dict[str, Any], reason: str
) -> None:
    st, transport = _store(), FakeTransport()
    st.table(table).rows[0].update(change)
    stats = await _run(st, transport)
    assert transport.sent == [] and stats.skipped == 1
    assert (_row(st)["status"], _row(st)["last_error"]) == ("skipped", reason)


async def test_temporary_failure_backs_off_then_gives_up() -> None:
    st = _store()
    down = vp.PushError("http_503", retryable=True)
    stats = await _run(st, FakeTransport(down))
    assert stats.retried == 1 and _row(st)["status"] == "pending"
    assert _row(st)["next_attempt_at"] == (NOW + timedelta(seconds=60)).isoformat()

    _row(st).update(attempts=vp.MAX_ATTEMPTS - 1, next_attempt_at=NOW.isoformat())
    stats = await _run(st, FakeTransport(down))
    assert stats.failed == 1 and _row(st)["status"] == "failed"


async def test_one_bad_token_does_not_block_the_other_phones() -> None:
    st = _store(devices=2)
    refused = vp.PushError("http_400", retryable=False)
    transport = FakeTransport(refused, refused)  # the batch, then phone 1 alone
    stats = await _run(st, transport)
    assert [len(batch) for batch in transport.sent] == [2, 1, 1]
    assert (stats.failed, stats.sent) == (1, 1)
    assert _row(st, 2)["status"] == "sent"


async def test_gives_up_on_a_row_that_was_never_recorded() -> None:
    st, transport = _store(), FakeTransport()
    _row(st).update(status="sending", attempts=vp.MAX_ATTEMPTS)
    stats = await _run(st, transport)
    assert transport.sent == [] and stats.failed == 1
    assert (_row(st)["status"], _row(st)["last_error"]) == ("failed", "gave_up")


async def test_a_second_tick_does_not_resend_a_claimed_row() -> None:
    st, transport = _store(), FakeTransport()
    lease = (NOW + timedelta(seconds=vp.CLAIM_LEASE_SECONDS)).isoformat()
    _row(st).update(status="sending", attempts=1, next_attempt_at=lease)
    await _run(st, transport)
    assert transport.sent == []
    await _run(st, transport, now=NOW + timedelta(seconds=vp.CLAIM_LEASE_SECONDS + 1))
    assert len(transport.sent) == 1


async def test_one_failed_write_does_not_lose_the_other_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    st = _store(devices=2)
    update = vp.VendorPushDispatcher._update

    def flaky(self: vp.VendorPushDispatcher, row_id: str, values: dict[str, Any]) -> None:
        if row_id == "push-1" and values.get("status") == "sent":
            raise RuntimeError("database blip")
        update(self, row_id, values)

    monkeypatch.setattr(vp.VendorPushDispatcher, "_update", flaky)
    await _run(st, FakeTransport())
    assert (_row(st, 1)["status"], _row(st, 2)["status"]) == ("sending", "sent")


async def test_unregistered_phone_is_revoked_from_the_send_ticket() -> None:
    st = _store()
    ticket = {"status": "error", "details": {"error": "DeviceNotRegistered"}}
    stats = await _run(st, FakeTransport([ticket]))
    assert stats.revoked == 1 and _row(st)["status"] == "failed"
    assert st.table("device_tokens").rows[0]["revoked_at"] is not None


@pytest.mark.parametrize(("registered_again", "revoked"), [(False, True), (True, False)])
async def test_receipt_revokes_unless_the_app_registered_again(
    registered_again: bool, revoked: bool
) -> None:
    st = _store()
    sent_at = NOW - timedelta(minutes=20)
    _row(st).update(status="sent", ticket_id="t-1", sent_at=sent_at.isoformat())
    if registered_again:
        st.table("device_tokens").rows[0]["last_seen_at"] = NOW.isoformat()
    receipts = {"t-1": {"status": "error", "details": {"error": "DeviceNotRegistered"}}}
    await _run(st, FakeTransport(receipts=receipts))
    assert (st.table("device_tokens").rows[0]["revoked_at"] is not None) is revoked
    assert _row(st)["receipt_checked_at"] == NOW.isoformat()


async def test_expo_transport_posts_json_and_classifies_failures() -> None:
    seen: list[httpx.Request] = []
    status = 200

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={"data": [{"status": "ok", "id": "t"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        transport = vp.ExpoTransport(client=client)
        assert await transport.send([{"to": TOKEN}]) == [{"status": "ok", "id": "t"}]
        assert str(seen[0].url) == vp.SEND_URL
        assert json.loads(seen[0].content) == [{"to": TOKEN}]
        assert "Authorization" not in seen[0].headers
        for code, retryable in ((429, True), (500, True), (400, False), (401, True), (403, True)):
            status = code
            with pytest.raises(vp.PushError) as caught:
                await transport.send([{"to": TOKEN}])
            assert caught.value.retryable is retryable


def test_tick_needs_the_internal_token() -> None:
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        assert client.post("/internal/dispatch/vendor-push-tick").status_code == 401
