"""Owner-scoped customer artifacts (Lane C-T3 / B2 A5).

Pickup QR, gift receipt, and pay-at-door must refuse another customer's
read/regenerate/confirm (and pay-at-door request) with no state change.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient

CUSTOMER_A_ID = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
DISPATCH_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
COURIER_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
CHECKOUT_GROUP_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
TOKEN_A = "customer-a-token"
TOKEN_B = "customer-b-token"
AUTH_HEADERS = {"Authorization": "Bearer test.jwt.placeholder"}


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[str]) -> FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def execute(self) -> MagicMock:
        rows = self._filtered_rows()
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows = list(self._parent.rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
            elif op == "in":
                allowed = set(value)
                rows = [row for row in rows if row.get(column) in allowed]
        return rows


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "orders": FakeTable(),
            "order_items": FakeTable(),
            "order_events": FakeTable(),
            "payments": FakeTable(),
            "vendors": FakeTable(),
            "invoices": FakeTable(),
            "refunds": FakeTable(),
            "gift_details": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _orders_snapshot(fake: FakeSupabaseClient) -> str:
    return json.dumps(fake.tables["orders"].rows, sort_keys=True, default=str)


def _mock_supabase(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> MagicMock:
    service_wrapper = MagicMock()
    service_wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr(
        "app.core.ratelimit.bump_rate_counter", lambda **_kwargs: (True, 0), raising=False
    )
    return service_wrapper


def _auth_headers(token: str = TOKEN_A) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_vendor(fake: FakeSupabaseClient) -> None:
    fake.tables["vendors"].rows.append(
        {"id": VENDOR_A_ID, "display_name": "Kamwala Trading"},
    )


def _seed_order(
    fake: FakeSupabaseClient,
    *,
    customer_id: str = CUSTOMER_A_ID,
    status: str = "ready",
    fulfilment: str = "pickup",
    is_gift: bool = False,
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_A_ID,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "vendor_id": VENDOR_A_ID,
            "customer_id": customer_id,
            "status": status,
            "fulfilment": fulfilment,
            "cod": False,
            "delivery_fee_ngwee": 5000,
            "created_at": "2026-07-10T10:00:00Z",
            "is_gift": is_gift,
        }
    )


def _seed_items(fake: FakeSupabaseClient) -> None:
    fake.tables["order_items"].rows.append(
        {
            "id": "cccccccc-cccc-cccc-cccc-cccccccccccc",
            "order_id": ORDER_A_ID,
            "qty": 1,
            "unit_price_ngwee": 25000,
            "title_snapshot": "Solar lamp",
            "variant_options": [],
        }
    )


def _seed_pickup_credentials(fake: FakeSupabaseClient) -> None:
    from app.services.pickup.tokens import derive_pin, hash_pin

    version = 1
    pin = derive_pin(order_id=ORDER_A_ID, version=version)
    for row in fake.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["pickup_qr_secret"] = "stored-static-secret"
            row["pickup_pin_hash"] = hash_pin(pin=pin, order_id=ORDER_A_ID)
            row["pickup_token_version"] = version
    return None


def _seed_gift_details(fake: FakeSupabaseClient) -> None:
    fake.tables["gift_details"].rows.append(
        {
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "buyer_id": CUSTOMER_A_ID,
            "recipient_name": "Chanda Banda",
            "message": "Happy birthday",
        }
    )


@pytest.fixture
def artifact_client(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, FakeSupabaseClient, dict[str, str]], None, None]:
    """HTTP client with switchable customer identity and in-memory Supabase."""
    who = {"user": CUSTOMER_A_ID}
    roles = {
        CUSTOMER_A_ID: frozenset({"customer"}),
        CUSTOMER_B_ID: frozenset({"customer"}),
    }

    def _jwt(token: str, settings: object) -> dict[str, int | str]:
        _ = token, settings
        return {"sub": who["user"], "exp": 9_999_999_999}

    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-signing-secret")
    monkeypatch.setattr("app.core.auth.verify_supabase_jwt", _jwt)
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda uid, service_client: roles.get(uid, frozenset()),
    )
    fake = FakeSupabaseClient()
    service_wrapper = _mock_supabase(monkeypatch, fake)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, fake, who
    app.dependency_overrides.clear()


class TestPickupQrOwnerScoped:
    def test_other_customer_read_and_regenerate_refused_no_state_change(
        self, artifact_client: tuple[TestClient, FakeSupabaseClient, dict[str, str]]
    ) -> None:
        client, fake, who = artifact_client
        _seed_vendor(fake)
        _seed_order(fake)
        _seed_items(fake)
        _seed_pickup_credentials(fake)
        before = _orders_snapshot(fake)

        who["user"] = CUSTOMER_B_ID
        read_detail = client.get(f"/account/orders/{ORDER_A_ID}", headers=_auth_headers(TOKEN_B))
        assert read_detail.status_code == 404
        assert read_detail.json()["error"]["code"] == "not_found"

        read_qr = client.get(
            f"/account/orders/{ORDER_A_ID}/pickup-qr", headers=_auth_headers(TOKEN_B)
        )
        assert read_qr.status_code == 404
        assert read_qr.json()["error"]["code"] == "not_found"

        regen_qr = client.get(
            f"/account/orders/{ORDER_A_ID}/pickup-qr", headers=_auth_headers(TOKEN_B)
        )
        assert regen_qr.status_code == 404
        assert before == _orders_snapshot(fake)

        who["user"] = CUSTOMER_A_ID
        owner_read = client.get(
            f"/account/orders/{ORDER_A_ID}/pickup-qr", headers=_auth_headers(TOKEN_A)
        )
        assert owner_read.status_code == 200
        owner_regen = client.get(
            f"/account/orders/{ORDER_A_ID}/pickup-qr", headers=_auth_headers(TOKEN_A)
        )
        assert owner_regen.status_code == 200
        for body in (owner_read.json(), owner_regen.json()):
            assert str(body["qr_token"]).startswith("r1.")
            assert body["qr_rotate_seconds"] == 60


class TestGiftReceiptOwnerScoped:
    def test_other_customer_read_refused_no_state_change(
        self, artifact_client: tuple[TestClient, FakeSupabaseClient, dict[str, str]]
    ) -> None:
        client, fake, who = artifact_client
        _seed_vendor(fake)
        _seed_order(fake, is_gift=True)
        _seed_items(fake)
        _seed_gift_details(fake)
        before = json.dumps(
            {name: table.rows for name, table in fake.tables.items()},
            sort_keys=True,
            default=str,
        )

        who["user"] = CUSTOMER_B_ID
        response = client.get(
            f"/account/orders/{ORDER_A_ID}/gift-receipt", headers=_auth_headers(TOKEN_B)
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert before == json.dumps(
            {name: table.rows for name, table in fake.tables.items()},
            sort_keys=True,
            default=str,
        )

        who["user"] = CUSTOMER_A_ID
        owner = client.get(
            f"/account/orders/{ORDER_A_ID}/gift-receipt", headers=_auth_headers(TOKEN_A)
        )
        assert owner.status_code == 200
        body = owner.json()
        assert body["recipient_name"] == "Chanda Banda"
        assert "unit_price" not in owner.text and "ngwee" not in owner.text


class TestPayAtDoorOwnerScoped:
    def test_other_customer_read_request_and_poll_refused_no_state_change(
        self,
        artifact_client: tuple[TestClient, FakeSupabaseClient, dict[str, str]],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        from app.services.dispatch.state import DispatchRow, DispatchStatus
        from app.services.payments import door as door_payments_module

        client, _fake, who = artifact_client
        door_calls = {"request": 0, "poll": 0}

        dispatch = DispatchRow(
            id=DISPATCH_ID,
            order_id=ORDER_A_ID,
            courier_partner_id=COURIER_ID,
            status=DispatchStatus.PICKED_UP,
            courier_reference=None,
            cod_amount_ngwee=45_000,
            quoted_price_ngwee=None,
            pod_photo_public_id=None,
            delivered_via=None,
            failure_reason=None,
            notify_count=0,
            last_notified_at=None,
            requested_at="2026-07-10T10:00:00Z",
            accepted_at="2026-07-10T10:05:00Z",
            picked_up_at="2026-07-10T11:00:00Z",
            delivered_at=None,
            failed_at=None,
            cancelled_at=None,
        )
        door_status = door_payments_module.DoorStatus(
            enabled=True,
            applies=True,
            dispatch_id=DISPATCH_ID,
            state="awaiting_arrival",
            amount_ngwee=45_000,
            arrived=False,
            settled_via=None,
            attempts_used=0,
            attempts_allowed=3,
            latest_attempt_status=None,
            latest_failure_reason=None,
            can_request=False,
            cash_allowed=False,
            exception_open=False,
        )

        monkeypatch.setattr(
            "app.routers.order_delivery.dispatch_service.order_owner_and_vendor",
            lambda _order_id: (CUSTOMER_A_ID, VENDOR_A_ID),
        )
        monkeypatch.setattr(
            "app.routers.order_delivery.dispatch_service.is_courier_dispatch_enabled",
            lambda: True,
        )
        monkeypatch.setattr(
            "app.routers.order_delivery.door_payments.is_pay_at_door_enabled",
            lambda: True,
        )
        monkeypatch.setattr(
            "app.routers.order_delivery.fetch_latest_dispatch_for_order",
            lambda _order_id: dispatch,
        )
        monkeypatch.setattr(
            "app.routers.order_delivery.door_payments.door_status",
            lambda _dispatch: door_status,
        )

        async def _track_request(**_kwargs: object) -> door_payments_module.DoorStatus:
            door_calls["request"] += 1
            return door_status

        async def _track_poll(**_kwargs: object) -> door_payments_module.DoorStatus:
            door_calls["poll"] += 1
            return door_status

        monkeypatch.setattr(
            "app.routers.order_delivery.door_payments.request_door_payment",
            _track_request,
        )
        monkeypatch.setattr(
            "app.routers.order_delivery.door_payments.poll_door_payment",
            _track_poll,
        )

        who["user"] = CUSTOMER_B_ID
        read = client.get(f"/account/orders/{ORDER_A_ID}/door-payment", headers=AUTH_HEADERS)
        assert read.status_code == 404
        request = client.post(
            f"/account/orders/{ORDER_A_ID}/door-payment", json={}, headers=AUTH_HEADERS
        )
        assert request.status_code == 404
        poll = client.post(
            f"/account/orders/{ORDER_A_ID}/door-payment/poll", headers=AUTH_HEADERS
        )
        assert poll.status_code == 404
        assert door_calls == {"request": 0, "poll": 0}

        who["user"] = CUSTOMER_A_ID
        owner_read = client.get(
            f"/account/orders/{ORDER_A_ID}/door-payment", headers=AUTH_HEADERS
        )
        assert owner_read.status_code == 200
        assert owner_read.json()["enabled"] is True