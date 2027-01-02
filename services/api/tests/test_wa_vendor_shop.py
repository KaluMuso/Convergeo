"""Shop landmark and hours change only when wa_vendor_shop is on."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.whatsapp.confirmations import handle_confirmation
from app.services.whatsapp.vendor_shop import handle_vendor_shop
from tests.confirmed_phone_fixtures import ConfirmedPhones
from tests.test_wa_safeguards import FakeDb

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
LOCATION_ID = "55555555-5555-4555-8555-555555555555"
PHONE = "+260971000099"


class _Resp:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Query:
    def __init__(self, table: str, world: dict[str, list[dict[str, Any]]]) -> None:
        self._table = table
        self._world = world
        self._filters: list[tuple[str, Any]] = []
        self._order: str | None = None
        self._values: dict[str, Any] | None = None
        self.client: _Client | None = None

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

    def order(self, column: str, **_k: Any) -> _Query:
        self._order = column
        return self

    def update(self, values: dict[str, Any]) -> _Query:
        self._values = values
        return self

    def execute(self) -> _Resp:
        rows = list(self._world.get(self._table, []))
        for column, expected in self._filters:
            rows = [row for row in rows if row.get(column) == expected]
        if self._order:
            column_name = self._order
            rows.sort(key=lambda row: str(row.get(column_name) or ""))
        if self._values is not None and self.client is not None:
            for row in rows:
                self.client.updates.append(
                    {"table": self._table, "id": row["id"], "values": self._values}
                )
        return _Resp(rows)


class _Client:
    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world
        self.auth = ConfirmedPhones(world)
        self.inserts: list[dict[str, Any]] = []
        self.updates: list[dict[str, Any]] = []
        self.rpcs: list[str] = []
        self.pending = FakeDb()

    def table(self, name: str) -> Any:
        if name == "notification_outbox":
            return _Insert(self)
        if name == "whatsapp_pending_actions":
            return self.pending.table(name)
        query = _Query(name, self.world)
        query.client = self
        return query

    def rpc(self, name: str, _params: dict[str, Any]) -> _Query:
        self.rpcs.append(name)
        return _Query(name, {})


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
        "feature_flags": [{"flag": "wa_vendor_shop", "enabled": enabled}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "whatsapp_vendor_numbers": [
            {"vendor_id": VENDOR_ID, "phone": PHONE, "revoked_at": None}
        ],
        "vendors": [
            {
                "id": VENDOR_ID,
                "owner_user_id": OWNER_ID,
                "status": "active",
                "kyc_tier": 1,
                "logo_url": None,
            }
        ],
        "vendor_locations": [
            {
                "id": LOCATION_ID,
                "vendor_id": VENDOR_ID,
                "status": "active",
                "landmark": "Old school",
                "hours": {"mon": {"open": "09:00", "close": "16:00"}},
            }
        ],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)
    # Review-rating merge is the profile router's concern, tested there.
    monkeypatch.setattr("app.routers.vendor_profile._restore_review_boosts", lambda *_a: None)


def _yes(client: _Client, message_id: str) -> None:
    code = client.inserts[-1]["payload"]["body"].split("Reply YES ")[1][:4]
    assert handle_confirmation(
        client,
        vendor={"vendor_id": VENDOR_ID, "owner_user_id": OWNER_ID},
        phone=PHONE,
        text=f"YES {code}",
        inbound_message_id=message_id,
    )


def test_flag_off_does_not_change_the_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=False))
    assert (
        handle_vendor_shop(
            client, phone=PHONE, text="landmark Ibex Hill", inbound_message_id="s1"
        )
        is False
    )
    assert client.updates == []


def test_landmark_and_hours_save(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=True))
    assert (
        handle_vendor_shop(
            client, phone=PHONE, text="landmark Ibex Hill", inbound_message_id="s2"
        )
        is True
    )
    assert client.updates == []
    _yes(client, "s2-yes")
    assert client.updates[0]["values"] == {"landmark": "Ibex Hill"}
    assert (
        handle_vendor_shop(
            client, phone=PHONE, text="hours tue 08:00-17:00", inbound_message_id="s3"
        )
        is True
    )
    assert len(client.updates) == 1
    _yes(client, "s3-yes")
    saved = client.updates[1]["values"]["hours"]
    assert saved["tue"] == {"open": "08:00", "close": "17:00"}
    assert saved["mon"]["open"] == "09:00"


def test_logo_stays_in_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=True))
    assert handle_vendor_shop(client, phone=PHONE, text="logo", inbound_message_id="s4") is True
    assert client.updates == []
    assert "app" in client.inserts[-1]["payload"]["body"]


def test_the_oldest_branch_is_edited_and_search_is_refreshed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    world = _world(enabled=True)
    main = {**world["vendor_locations"][0], "created_at": "2026-01-01"}
    newer = {**main, "id": "66666666-6666-4666-8666-666666666666", "created_at": "2026-06-01"}
    world["vendor_locations"] = [newer, main]
    client = _Client(world)
    handle_vendor_shop(client, phone=PHONE, text="landmark Ibex Hill", inbound_message_id="s5")
    _yes(client, "s5-yes")
    assert [update["id"] for update in client.updates] == [LOCATION_ID]
    assert "search_upsert_vendor" in client.rpcs
    assert "search_cascade_vendor_children" in client.rpcs


def test_shop_switched_off_before_yes_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=True))
    handle_vendor_shop(client, phone=PHONE, text="landmark Ibex Hill", inbound_message_id="s6")
    client.world["feature_flags"][0]["enabled"] = False
    _yes(client, "s6-yes")
    assert client.updates == []
    assert "switched off" in client.inserts[-1]["payload"]["body"]
