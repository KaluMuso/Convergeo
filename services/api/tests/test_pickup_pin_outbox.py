"""The pickup PIN must never be persisted in notification_outbox (reference only)."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.routers import vendor_orders
from app.services.notifications.adapters.base import FailureKind, NoopAdapter, SendResult
from app.services.notifications.dedupe import build_dedupe_key
from app.services.notifications.dispatcher import NotificationDispatcher
from app.services.pickup.issue import PickupIssueResult
from app.services.pickup.notify import (
    PIN_PLACEHOLDER_DETAILS,
    PIN_REF_KEY,
    build_pin_ref,
    resolve_pickup_secrets,
)
from app.services.pickup.tokens import derive_pin, hash_pin, verify_pin
from app.supabase_client import SupabaseServiceClient
from tests.test_dispatcher import InMemoryOutboxStore, _seed_row

ORDER_ID = "0b1c2d3e-0000-4000-8000-000000000001"
SECRET = "test-service-role-secret"


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SECRET)


class _OrdersTable:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self._row = row

    def select(self, *_a: Any) -> _OrdersTable:
        return self

    def eq(self, *_a: Any) -> _OrdersTable:
        return self

    def maybe_single(self) -> _OrdersTable:
        return self

    def execute(self) -> MagicMock:
        return MagicMock(data=self._row)


class _OrdersClient:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self._row = row

    def table(self, name: str) -> _OrdersTable:
        assert name == "orders"
        return _OrdersTable(self._row)


def _ready_row(version: int = 1, status: str = "ready") -> dict[str, Any]:
    pin = derive_pin(order_id=ORDER_ID, version=version)
    return {
        "status": status,
        "pickup_token_version": version,
        "pickup_pin_hash": hash_pin(pin=pin, order_id=ORDER_ID),
    }


def _ref_payload(version: int = 1) -> dict[str, Any]:
    return {
        "recipient_id": "user-1",
        "order_reference": "0B1C2D3E",
        "pickup_details": PIN_PLACEHOLDER_DETAILS,
        PIN_REF_KEY: build_pin_ref(order_id=ORDER_ID, version=version),
    }


def test_resolve_fills_pin_without_mutating_stored_payload() -> None:
    payload = _ref_payload()
    resolved = resolve_pickup_secrets(_OrdersClient(_ready_row()), payload)
    assert resolved is not None
    pin = derive_pin(order_id=ORDER_ID, version=1)
    assert resolved["pickup_pin"] == pin
    assert resolved["pickup_details"] == f"PIN {pin}"
    assert PIN_REF_KEY not in resolved
    assert "pickup_pin" not in payload
    assert payload["pickup_details"] == PIN_PLACEHOLDER_DETAILS
    assert verify_pin(pin=pin, order_id=ORDER_ID, pin_hash=_ready_row()["pickup_pin_hash"])


def test_resolve_passthrough_without_ref() -> None:
    payload = {"order_reference": "X"}
    assert resolve_pickup_secrets(_OrdersClient(None), payload) is payload


@pytest.mark.parametrize(
    "row",
    [
        None,
        _ready_row(version=2),  # token re-issued since enqueue
        _ready_row(status="completed"),  # already collected / moved on
        {**_ready_row(), "pickup_pin_hash": None},
        {**_ready_row(), "pickup_pin_hash": "deadbeef"},  # legacy random PIN
    ],
)
def test_resolve_refuses_stale_or_unverifiable(row: dict[str, Any] | None) -> None:
    assert resolve_pickup_secrets(_OrdersClient(row), _ref_payload(version=1)) is None


def test_resolve_refuses_malformed_ref() -> None:
    bad = {PIN_REF_KEY: {"order_id": ORDER_ID, "version": 0}}
    assert resolve_pickup_secrets(_OrdersClient(_ready_row()), bad) is None
    assert resolve_pickup_secrets(_OrdersClient(_ready_row()), {PIN_REF_KEY: "x"}) is None


def test_gift_enqueue_stores_reference_not_pin() -> None:
    store = InMemoryOutboxStore()
    service = MagicMock()
    service.client = store
    vendor_orders._enqueue_gift_pickup_pin(
        service,
        order_id=ORDER_ID,
        gift={"recipient_phone": "+260971234567", "shop_name": "Shop"},
        version=3,
    )
    (row,) = store.outbox.values()
    blob = json.dumps(row["payload"])
    assert derive_pin(order_id=ORDER_ID, version=3) not in blob
    assert "pickup_pin" not in row["payload"]
    assert row["payload"][PIN_REF_KEY] == {"order_id": ORDER_ID, "version": 3}


def test_ready_for_pickup_emits_reference_only(monkeypatch: pytest.MonkeyPatch) -> None:
    pin = derive_pin(order_id=ORDER_ID, version=1)
    monkeypatch.setattr(
        vendor_orders,
        "issue_pickup_tokens",
        lambda **_k: PickupIssueResult(
            order_id=ORDER_ID, vendor_id="v", qr_token="QR-SECRET", pin=pin, token_version=1
        ),
    )
    monkeypatch.setattr(vendor_orders, "_gift_recipient_for_order", lambda *_a, **_k: None)
    monkeypatch.setattr(vendor_orders, "_load_vendor_for_owner", lambda *_a, **_k: {"id": "v"})
    monkeypatch.setattr(
        vendor_orders,
        "_load_order_row",
        lambda *_a, **_k: {"id": ORDER_ID, "vendor_id": "v", "fulfilment": "pickup"},
    )
    monkeypatch.setattr(vendor_orders, "_assert_vendor_owns_order", lambda **_k: None)
    monkeypatch.setattr(vendor_orders, "_execute_vendor_action", lambda **_k: MagicMock())
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(
        vendor_orders,
        "emit_order_lifecycle",
        lambda *_a, **k: captured.append(k["extra"]),
    )
    vendor_orders.ready_for_pickup_vendor_order(ORDER_ID, MagicMock(id="u"), MagicMock())
    (extra,) = captured
    blob = json.dumps(extra)
    assert pin not in blob
    assert "QR-SECRET" not in blob
    assert "pickup_pin" not in extra and "pickup_qr_token" not in extra
    assert extra[PIN_REF_KEY] == {"order_id": ORDER_ID, "version": 1}


class _StoreWithOrders(InMemoryOutboxStore):
    def __init__(self, order_row: dict[str, Any] | None) -> None:
        super().__init__()
        self._order_row = order_row

    def table(self, name: str) -> Any:
        if name == "orders":
            return _OrdersTable(self._order_row)
        return super().table(name)


def _dispatcher(store: InMemoryOutboxStore, adapter: NoopAdapter) -> NotificationDispatcher:
    service = SupabaseServiceClient(MagicMock())
    service._client = store  # type: ignore[assignment]
    return NotificationDispatcher(
        service,
        {"whatsapp": adapter, "sms": adapter, "email": adapter},
        batch_size=10,
        max_attempts=3,
        backoff_base_seconds=60,
        channel_pace_seconds={"whatsapp": 0, "sms": 0, "email": 0},
    )


@pytest.mark.asyncio
async def test_dispatcher_sends_real_pin_but_row_stays_pin_free() -> None:
    store = _StoreWithOrders(_ready_row())
    adapter = NoopAdapter()
    row = _seed_row(
        store, event_type="order_ready_pickup", entity_id=ORDER_ID, payload=_ref_payload()
    )
    stats = await _dispatcher(store, adapter).run_batch()
    assert stats.sent == 1
    pin = derive_pin(order_id=ORDER_ID, version=1)
    assert adapter.sent[0].payload["pickup_pin"] == pin
    assert adapter.sent[0].payload["pickup_details"] == f"PIN {pin}"
    assert pin not in json.dumps(store.outbox[row["id"]]["payload"])


@pytest.mark.asyncio
async def test_failed_send_fallback_row_and_retry_never_persist_pin() -> None:
    store = _StoreWithOrders(_ready_row())
    key = build_dedupe_key("order_ready_pickup", ORDER_ID, "whatsapp")
    adapter = NoopAdapter(
        failures={
            key: SendResult(success=False, failure_kind=FailureKind.PERMANENT, message="nope")
        }
    )
    _seed_row(store, event_type="order_ready_pickup", entity_id=ORDER_ID, payload=_ref_payload())
    await _dispatcher(store, adapter).run_batch()
    pin = derive_pin(order_id=ORDER_ID, version=1)
    for stored in store.outbox.values():
        assert pin not in json.dumps(stored["payload"])
        assert "pickup_pin" not in stored["payload"]


@pytest.mark.asyncio
async def test_stale_ref_is_not_sent_and_row_closed() -> None:
    store = _StoreWithOrders(_ready_row(version=2))
    adapter = NoopAdapter()
    row = _seed_row(
        store, event_type="order_ready_pickup", entity_id=ORDER_ID, payload=_ref_payload(1)
    )
    stats = await _dispatcher(store, adapter).run_batch()
    assert adapter.sent == []
    assert stats.skipped == 1
    stored = store.outbox[row["id"]]
    assert stored["status"] == "sent"
    assert stored["payload"]["suppression_reason"] == "pickup_pin_unavailable"


# --- transient resolve errors stay retryable ---------------------------------


class _BrokenOrdersClient:
    def table(self, name: str) -> Any:
        raise ConnectionError("db down")


def test_resolve_raises_transient_error_on_db_failure() -> None:
    from app.services.pickup.notify import PinResolveTransientError

    with pytest.raises(PinResolveTransientError):
        resolve_pickup_secrets(_BrokenOrdersClient(), _ref_payload())


class _FlakyOrdersStore(_StoreWithOrders):
    def __init__(self) -> None:
        super().__init__(_ready_row())
        self.broken = True

    def table(self, name: str) -> Any:
        if name == "orders" and self.broken:
            raise ConnectionError("db down")
        return super().table(name)


@pytest.mark.asyncio
async def test_transient_resolve_error_keeps_row_pending_then_sends() -> None:
    from datetime import UTC, datetime, timedelta

    store = _FlakyOrdersStore()
    adapter = NoopAdapter()
    row = _seed_row(
        store, event_type="order_ready_pickup", entity_id=ORDER_ID, payload=_ref_payload()
    )
    dispatcher = _dispatcher(store, adapter)
    now = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)

    stats = await dispatcher.run_batch(now=now)
    assert stats.retried == 1
    assert adapter.sent == []
    stored = store.outbox[row["id"]]
    assert stored["status"] == "pending"  # not dropped, not suppressed
    assert stored["attempts"] == 1
    assert stored["next_retry_at"] is not None
    assert "suppression_reason" not in stored["payload"]

    store.broken = False
    stats = await dispatcher.run_batch(now=now + timedelta(hours=1))
    assert stats.sent == 1
    assert adapter.sent[0].payload["pickup_pin"] == derive_pin(order_id=ORDER_ID, version=1)


@pytest.mark.asyncio
async def test_transient_resolve_error_after_max_attempts_hands_over_to_the_email() -> None:
    store = _FlakyOrdersStore()
    row = _seed_row(
        store,
        event_type="order_ready_pickup",
        entity_id=ORDER_ID,
        payload=_ref_payload(),
        attempts=2,
    )
    stats = await _dispatcher(store, NoopAdapter()).run_batch()
    # The PIN could not be read, but the order is still ready: the WhatsApp row is closed with
    # a reason and the buyer gets the plain email (no PIN) instead of nothing.
    assert stats.skipped == 1
    held = store.outbox[row["id"]]
    assert held["payload"]["suppression_reason"] == "whatsapp_code_unreadable"
    assert [r["channel"] for r in store.outbox.values() if r["id"] != row["id"]] == ["email"]


# --- per-order wrong-PIN lockout ---------------------------------------------

VENDOR = "33333333-3333-4333-8333-333333333333"


def _patch_verify(
    monkeypatch: pytest.MonkeyPatch, *, locked_seconds: int, pin_ok: bool
) -> dict[str, Any]:
    from app.services.pickup import verify as v

    calls: dict[str, Any] = {"failures": 0, "verified": 0}
    pin = "123456"
    monkeypatch.setattr(
        v,
        "_fetch_pickup_state",
        lambda _oid: {
            "vendor_id": VENDOR,
            "pin_hash": hash_pin(pin=pin if pin_ok else "000000", order_id=ORDER_ID),
            "token_version": 1,
        },
    )
    def _reserve(*_a: Any) -> int:
        calls["failures"] += 1
        return locked_seconds

    monkeypatch.setattr(v, "_reserve_pin_attempt", _reserve)
    monkeypatch.setattr(
        v, "_verify_pickup", lambda **_k: calls.__setitem__("verified", calls["verified"] + 1)
    )
    return calls


def _by_pin(pin: str) -> None:
    from app.services.pickup.verify import verify_pickup_by_pin

    verify_pickup_by_pin(order_id=ORDER_ID, pin=pin, vendor_id=VENDOR, actor_id=VENDOR)


def test_wrong_pin_is_recorded_as_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.errors import AppError

    calls = _patch_verify(monkeypatch, locked_seconds=0, pin_ok=True)
    with pytest.raises(AppError) as exc:
        _by_pin("999999")
    assert exc.value.code == "pickup_invalid_pin"
    assert calls["failures"] == 1


def test_locked_order_rejects_even_the_correct_pin(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.errors import AppError

    calls = _patch_verify(monkeypatch, locked_seconds=600, pin_ok=True)
    with pytest.raises(AppError) as exc:
        _by_pin("123456")
    assert exc.value.code == "pickup_pin_locked"
    assert exc.value.http_status == 429
    assert exc.value.details["retry_after_seconds"] == 600
    assert exc.value.details["message_key"] == "vendor.scan.errors.pinLocked"
    assert calls["verified"] == 0


def test_correct_pin_when_not_locked_verifies(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_verify(monkeypatch, locked_seconds=0, pin_ok=True)
    _by_pin("123456")
    assert calls["verified"] == 1 and calls["failures"] == 1  # attempt reserved first


def test_lock_lookup_error_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.pickup import verify as v

    class _Res:
        ok = False
        rows: list[str] = []
        error = "boom"

    monkeypatch.setattr(v, "run_sql_script", lambda _s: _Res())
    with pytest.raises(RuntimeError):
        v._reserve_pin_attempt(ORDER_ID, VENDOR)


def test_reservation_is_one_serialised_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.pickup import verify as v

    seen: list[str] = []

    class _Res:
        ok = True
        rows = ["0"]
        error = ""

    def _run(script: str) -> _Res:
        seen.append(script)
        return _Res()

    monkeypatch.setattr(v, "run_sql_script", _run)
    assert v._reserve_pin_attempt(ORDER_ID, VENDOR) == 0
    script = seen[0]
    assert script.index("pg_advisory_xact_lock") < script.index("INSERT INTO public.audit_log")
    assert script.strip().startswith("BEGIN;") and script.strip().endswith("COMMIT;")


def test_reservation_reports_seconds_when_locked(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.pickup import verify as v

    class _Res:
        ok = True
        rows = ["421"]
        error = ""

    monkeypatch.setattr(v, "run_sql_script", lambda _s: _Res())
    assert v._reserve_pin_attempt(ORDER_ID, VENDOR) == 421
