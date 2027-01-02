"""Stock plus and minus only when wa_vendor_stock is on."""

from __future__ import annotations

from typing import Any

import pytest
from app.errors import AppError
from app.services.whatsapp.confirmations import handle_confirmation
from app.services.whatsapp.vendor_stock import handle_vendor_stock
from tests.confirmed_phone_fixtures import ConfirmedPhones
from tests.test_wa_safeguards import FakeDb

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
LISTING_ID = "66666666-6666-4666-8666-666666666666"
PHONE = "+260971000099"


class _Resp:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Query:
    def __init__(self, table: str, world: dict[str, list[dict[str, Any]]]) -> None:
        self._table = table
        self._world = world
        self._filters: list[tuple[str, Any]] = []

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append((column, value))
        return self

    def is_(self, column: str, _null: str) -> _Query:
        self._filters.append((column, None))
        return self

    def limit(self, *_a: Any) -> _Query:
        return self

    def order(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def execute(self) -> _Resp:
        rows = list(self._world.get(self._table, []))
        for column, expected in self._filters:
            rows = [row for row in rows if row.get(column) == expected]
        return _Resp(rows)


class _Client:
    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world
        self.auth = ConfirmedPhones(world)
        self.inserts: list[dict[str, Any]] = []
        self.pending = FakeDb()

    def table(self, name: str) -> Any:
        if name == "notification_outbox":
            return _Insert(self)
        if name == "whatsapp_pending_actions":
            return self.pending.table(name)
        return _Query(name, self.world)


class _Insert:
    def __init__(self, client: _Client) -> None:
        self._client = client
        self._row: dict[str, Any] = {}

    def insert(self, row: dict[str, Any]) -> _Insert:
        self._row = row
        return self

    def execute(self) -> _Resp:
        self._client.inserts.append(self._row)
        return _Resp([self._row])


def _world(*, enabled: bool) -> dict[str, list[dict[str, Any]]]:
    return {
        "feature_flags": [{"flag": "wa_vendor_stock", "enabled": enabled}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "whatsapp_vendor_numbers": [
            {"vendor_id": VENDOR_ID, "phone": PHONE, "revoked_at": None}
        ],
        "vendors": [
            {"id": VENDOR_ID, "owner_user_id": OWNER_ID, "status": "active", "kyc_tier": 1}
        ],
        "vendor_listings": [
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "title_override": "Copy paper",
                "status": "active",
                "sale_unit": "each",
                "unit_step_milli": 1000,
            }
        ],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)


def _yes(client: _Client, message_id: str, code: str | None = None) -> None:
    code = code or client.inserts[-1]["payload"]["body"].split("Reply YES ")[1][:4]
    assert handle_confirmation(
        client,
        vendor={"vendor_id": VENDOR_ID, "owner_user_id": OWNER_ID},
        phone=PHONE,
        text=f"YES {code}",
        inbound_message_id=message_id,
    )


def test_flag_off_does_not_adjust(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    called = False

    def _adjust(*_a: Any, **_k: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=False))
    handled = handle_vendor_stock(
        client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k1"
    )
    assert handled is False
    assert called is False


def test_plus_one_calls_the_stock_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    seen: dict[str, Any] = {}

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    handled = handle_vendor_stock(
        client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k2"
    )
    assert handled is True
    assert seen == {}
    _yes(client, "k2-yes")
    assert seen["p_delta"] == 1
    assert seen["p_listing_id"] == LISTING_ID
    assert seen["p_vendor_id"] == VENDOR_ID
    assert seen["p_actor_id"] == OWNER_ID
    assert "+1" in client.inserts[-1]["payload"]["body"]


def test_repeated_deliveries_change_the_stock_once(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    operations: list[str] = []

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        operations.append(kwargs["p_operation_id"])
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    for _ in range(2):
        handle_vendor_stock(
            client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k3"
        )
    assert len(client.inserts) == 1
    code = client.inserts[-1]["payload"]["body"].split("Reply YES ")[1][:4]
    _yes(client, "k3-yes", code)
    _yes(client, "k3-yes", code)
    assert len(operations) == 1


def test_stock_switched_off_before_yes_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)

    def _adjust(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise AssertionError("must not adjust")

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    handle_vendor_stock(client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k9")
    client.world["feature_flags"][0]["enabled"] = False
    _yes(client, "k9-yes")
    assert "switched off" in client.inserts[-1]["payload"]["body"]


def test_a_catalogue_listing_is_found_by_product_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    seen: dict[str, Any] = {}

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    world = _world(enabled=True)
    world["vendor_listings"][0].update(title_override=None, products={"name": "A4 ream"})
    client = _Client(world)
    handle_vendor_stock(client, phone=PHONE, text="stock A4 ream +2", inbound_message_id="k5")
    _yes(client, "k5-yes")
    assert seen["p_listing_id"] == LISTING_ID
    assert "A4 ream" in client.inserts[-1]["payload"]["body"]


def test_branch_stock_is_sent_to_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)

    def _adjust(_service: Any, **_k: Any) -> dict[str, Any]:
        raise AppError("stock.location_required", "Stock adjustment was rejected", 409)

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    handle_vendor_stock(client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k6")
    _yes(client, "k6-yes")
    body = client.inserts[-1]["payload"]["body"]
    assert "per branch" in body and "again" not in body


def test_a_second_yes_moves_the_stock_once_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    moves: list[int] = []

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        moves.append(kwargs["p_delta"])
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    handle_vendor_stock(client, phone=PHONE, text="stock Copy paper +5", inbound_message_id="k10")
    code = client.inserts[-1]["payload"]["body"].split("Reply YES ")[1][:4]
    _yes(client, "k10-yes", code)
    result = client.inserts[-1]["payload"]["body"]
    _yes(client, "k10-again", code)
    repeat = client.inserts[-1]["payload"]["body"]
    assert moves == [5]
    assert result in repeat and "Do not send the command again" in repeat
