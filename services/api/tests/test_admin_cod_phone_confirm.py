"""COD phone confirmation before dispatch — authz and guards."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.services.identity import AuthLookupError
from app.services.orders.cod_phone_confirm import (
    confirm_cod_phone,
    require_cod_phone_confirmed_for_dispatch,
)
from app.services.orders.state import OrderEvent
from fastapi.testclient import TestClient
from tests.test_admin_orders import (
    ADMIN_ID,
    ORDER_ID,
    VALID_TOKEN,
    FakeSupabaseClient,
    _mock_audit_insert,
    _mock_roles,
    _mock_verify,
)

LOGISTICS_ID = "77777777-7777-7777-7777-777777777777"
RBAC_LOGISTICS = "rbac_logistics"

pytest_plugins = ["tests.test_admin_orders"]


@pytest.fixture
def cod_phone_client(
    fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    app = create_app()
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: service_wrapper)
    _mock_audit_insert(monkeypatch)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_require_guard_blocks_cod_without_confirmation() -> None:
    with pytest.raises(AppError) as exc:
        require_cod_phone_confirmed_for_dispatch({"cod": True})
    assert exc.value.code == "cod_phone_confirm_required"

    require_cod_phone_confirmed_for_dispatch({"cod": False})
    require_cod_phone_confirmed_for_dispatch(
        {"cod": True, "cod_phone_confirmed_at": "2026-01-01T00:00:00Z"}
    )


def test_confirm_cod_phone_idempotent(fake_client: FakeSupabaseClient) -> None:
    fake_client.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "cod": True,
            "cod_phone_confirmed_at": "2026-01-01T10:00:00+00:00",
            "cod_phone_confirmed_by": ADMIN_ID,
        }
    )
    service = MagicMock()
    service.client = fake_client
    result = confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID)
    assert result["idempotent_replay"] is True


def test_manual_dispatch_rejects_unconfirmed_cod(
    cod_phone_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    fake_client.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "status": "processing",
            "fulfilment": "delivery",
            "cod": True,
            "vendor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "customer_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            "checkout_group_id": "cccccccc-cccc-cccc-cccc-cccccccccccc",
            "delivery_fee_ngwee": 0,
            "created_at": "2026-01-01T10:00:00+00:00",
        }
    )

    response = cod_phone_client.post(
        f"/admin/orders/{ORDER_ID}/dispatch",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "courier": "yango",
            "tracking_note": "Test",
            "event": OrderEvent.SHIP.value,
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "cod_phone_confirm_required"


def test_logistics_role_can_confirm_phone(
    cod_phone_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch, LOGISTICS_ID)
    _mock_roles(monkeypatch, {LOGISTICS_ID: frozenset({RBAC_LOGISTICS})})

    def load_perms(user: Any, _svc: Any) -> frozenset[str]:
        return frozenset({"logistics.manage"}) if RBAC_LOGISTICS in user.roles else frozenset()

    monkeypatch.setattr("app.core.auth.load_admin_permissions", load_perms)
    monkeypatch.setattr("app.core.auth.load_custom_role_permissions", load_perms)
    fake_client.tables["orders"].rows.append({"id": ORDER_ID, "cod": True})

    response = cod_phone_client.post(
        f"/admin/orders/{ORDER_ID}/cod/confirm-phone",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={},
    )
    assert response.status_code == 200, response.text
    row = fake_client.tables["orders"].rows[0]
    assert row.get("cod_phone_confirmed_at")
    assert row.get("cod_phone_confirmed_by") == LOGISTICS_ID


def test_finance_read_cannot_confirm_phone(
    cod_phone_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    finance_read_id = "88888888-8888-8888-8888-888888888888"
    _mock_verify(monkeypatch, finance_read_id)
    _mock_roles(monkeypatch, {finance_read_id: frozenset({"rbac_finance_read"})})
    monkeypatch.setattr(
        "app.core.auth.load_admin_permissions",
        lambda _user, _svc: frozenset({"finance.read"}),
    )
    monkeypatch.setattr(
        "app.core.auth.load_custom_role_permissions",
        lambda _user, _svc: frozenset({"finance.read"}),
    )
    fake_client.tables["orders"].rows.append({"id": ORDER_ID, "cod": True})

    response = cod_phone_client.post(
        f"/admin/orders/{ORDER_ID}/cod/confirm-phone",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    ("actor_roles", "refused"),
    [(frozenset({"admin"}), True), (frozenset({"admin", "superadmin"}), False)],
)
def test_owner_cannot_confirm_own_shop_order_unless_superadmin(
    fake_client: FakeSupabaseClient, actor_roles: frozenset[str], refused: bool
) -> None:
    shop_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    fake_client.tables["vendors"].rows.append({"id": shop_id, "owner_user_id": ADMIN_ID})
    fake_client.tables["orders"].rows.append({"id": ORDER_ID, "cod": True, "vendor_id": shop_id})
    service = MagicMock()
    service.client = fake_client

    if not refused:
        confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID, actor_roles=actor_roles)
        assert fake_client.tables["orders"].rows[-1]["cod_phone_confirmed_by"] == ADMIN_ID
        return

    with pytest.raises(AppError) as exc:
        confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID, actor_roles=actor_roles)
    assert exc.value.code == "cod_phone_confirm_own_shop"
    assert not fake_client.tables["orders"].rows[-1].get("cod_phone_confirmed_at")


def test_owner_cannot_replay_a_confirmation_on_their_own_shop_order(
    fake_client: FakeSupabaseClient,
) -> None:
    shop_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    fake_client.tables["vendors"].rows.append({"id": shop_id, "owner_user_id": ADMIN_ID})
    fake_client.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "cod": True,
            "vendor_id": shop_id,
            "cod_phone_confirmed_at": "2026-01-01T10:00:00+00:00",
            "cod_phone_confirmed_by": LOGISTICS_ID,
        }
    )
    service = MagicMock()
    service.client = fake_client
    with pytest.raises(AppError) as exc:
        confirm_cod_phone(
            service, order_id=ORDER_ID, actor_id=ADMIN_ID, actor_roles=frozenset({"admin"})
        )
    assert exc.value.code == "cod_phone_confirm_own_shop"


SHOP_ID = "aaaaaaaa-2222-2222-2222-aaaaaaaaaaaa"
BUSINESS_ID = "bbbbbbbb-2222-2222-2222-bbbbbbbbbbbb"
OTHER_ID = "99999999-9999-9999-9999-999999999999"


@pytest.mark.parametrize(
    ("business_owner", "seat", "refused"),
    [
        (ADMIN_ID, None, True),
        (OTHER_ID, {"user_id": ADMIN_ID, "role": "manager", "status": "active"}, True),
        (OTHER_ID, {"invite_msisdn": "260970000001", "role": "staff", "status": "invited"}, True),
        (OTHER_ID, {"user_id": ADMIN_ID, "status": "active", "branch_ids": [SHOP_ID]}, True),
        (OTHER_ID, {"user_id": ADMIN_ID, "status": "revoked"}, False),
        (OTHER_ID, {"user_id": ADMIN_ID, "status": "active", "branch_ids": [OTHER_ID]}, False),
        (OTHER_ID, {"invite_msisdn": "260970000002", "status": "invited"}, False),
        (OTHER_ID, None, False),
    ],
)
def test_shop_managers_and_staff_cannot_confirm_their_shops_order(
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    business_owner: str,
    seat: dict[str, Any] | None,
    refused: bool,
) -> None:
    _mock_confirmed_phone(monkeypatch, "260970000001")
    service, rows = _shop_with_seat(fake_client, business_owner, seat, "+260 970 000001")

    if not refused:
        confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID)
        assert rows["orders"][0]["cod_phone_confirmed_by"] == ADMIN_ID
        return

    with pytest.raises(AppError) as exc:
        confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID)
    assert exc.value.code == "cod_phone_confirm_own_shop"
    assert not rows["orders"][0].get("cod_phone_confirmed_at")


def _mock_confirmed_phone(monkeypatch: pytest.MonkeyPatch, result: str | None) -> None:
    def lookup(_service: Any, *, user_id: str) -> str | None:
        if result == "outage":
            raise AuthLookupError("down")
        return result

    monkeypatch.setattr(
        "app.services.orders.cod_phone_confirm.lookup_confirmed_phone_strict", lookup
    )


def _shop_with_seat(
    fake_client: FakeSupabaseClient,
    business_owner: str,
    seat: dict[str, Any] | None,
    profile_phone: str | None,
) -> tuple[MagicMock, dict[str, list[dict[str, Any]]]]:
    rows: dict[str, list[dict[str, Any]]] = {
        "vendors": [{"id": SHOP_ID, "owner_user_id": OTHER_ID, "business_id": BUSINESS_ID}],
        "vendor_businesses": [{"id": BUSINESS_ID, "owner_user_id": business_owner}],
        "vendor_business_staff": [{"business_id": BUSINESS_ID, **seat}] if seat else [],
        "profiles": [{"id": ADMIN_ID, "phone": profile_phone}],
        "orders": [{"id": ORDER_ID, "cod": True, "vendor_id": SHOP_ID}],
    }
    for name, table_rows in rows.items():
        fake_client.tables.setdefault(name, type(fake_client.tables["orders"])()).rows = table_rows
    service = MagicMock()
    service.client = fake_client
    return service, rows


@pytest.mark.parametrize("profile_phone", [None, "260970000009"])
@pytest.mark.parametrize(
    ("confirmed", "code"),
    [
        ("260970000001", "cod_phone_confirm_own_shop"),
        (None, "cod_phone_confirm_phone_needed"),
        ("outage", "cod_phone_confirm_check_failed"),
        ("260970000002", None),
    ],
)
def test_invited_seat_is_matched_by_the_confirmed_auth_phone(
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    profile_phone: str | None,
    confirmed: str | None,
    code: str | None,
) -> None:
    _mock_confirmed_phone(monkeypatch, confirmed)
    seat = {"invite_msisdn": "260970000001", "role": "manager", "status": "invited"}
    service, rows = _shop_with_seat(fake_client, OTHER_ID, seat, profile_phone)

    if code is None:
        confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID)
        assert rows["orders"][0]["cod_phone_confirmed_by"] == ADMIN_ID
    else:
        with pytest.raises(AppError) as exc:
            confirm_cod_phone(service, order_id=ORDER_ID, actor_id=ADMIN_ID)
        assert exc.value.code == code
        assert not rows["orders"][0].get("cod_phone_confirmed_at")

    confirm_cod_phone(
        service, order_id=ORDER_ID, actor_id=ADMIN_ID, actor_roles=frozenset({"superadmin"})
    )
    assert rows["orders"][0]["cod_phone_confirmed_at"]
