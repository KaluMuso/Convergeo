"""Cash orders waiting for the confirmation call: the admin list, and the checkout phone.

#2004. The list shows no phone. The order page shows the phone typed at checkout only to
admins who may confirm it, only on cash orders.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient
from tests.test_admin_orders import (
    ADMIN_ID,
    CHECKOUT_GROUP_ID,
    CUSTOMER_ID,
    ORDER_B_ID,
    ORDER_ID,
    VALID_TOKEN,
    VENDOR_ID,
    FakeSupabaseClient,
    FakeTable,
    _mock_audit_insert,
    _mock_roles,
    _mock_verify,
)

pytest_plugins = ["tests.test_admin_orders"]

TYPED_PHONE = "+260977123456"
HEADERS = {"Authorization": f"Bearer {VALID_TOKEN}"}
READER_ID = "99999999-9999-9999-9999-999999999999"


@pytest.fixture
def client(
    fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    fake_client.tables["checkout_groups"] = FakeTable()
    app = create_app()
    wrapper = MagicMock()
    wrapper.client = fake_client
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: wrapper)
    _mock_audit_insert(monkeypatch)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _order(order_id: str, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": order_id,
        "status": "confirmed",
        "fulfilment": "delivery",
        "cod": True,
        "cod_phone_confirmed_at": None,
        "vendor_id": VENDOR_ID,
        "customer_id": CUSTOMER_ID,
        "checkout_group_id": CHECKOUT_GROUP_ID,
        "delivery_fee_ngwee": 0,
        "created_at": "2026-12-24T09:00:00+00:00",
    }
    row.update(overrides)
    return row


def _seed(fake_client: FakeSupabaseClient, *orders: dict[str, Any]) -> None:
    fake_client.tables["orders"].rows.extend(orders)
    fake_client.tables["vendors"].rows.append(
        {"id": VENDOR_ID, "display_name": "Chitenge House", "slug": "chitenge-house"}
    )
    fake_client.tables["profiles"].rows.append(
        {"id": CUSTOMER_ID, "phone": None, "display_name": "Mwila"}
    )
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": TYPED_PHONE}
    )


def _as_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})


def _as_restricted(monkeypatch: pytest.MonkeyPatch, permissions: frozenset[str]) -> None:
    _mock_verify(monkeypatch, READER_ID)
    _mock_roles(monkeypatch, {READER_ID: frozenset({"rbac_cod_calls"})})
    monkeypatch.setattr("app.core.auth.load_admin_permissions", lambda _u, _s: permissions)
    monkeypatch.setattr("app.core.auth.load_custom_role_permissions", lambda _u, _s: permissions)
    monkeypatch.setattr("app.core.admin_pii.load_admin_permissions", lambda _u, _s: permissions)


def test_board_lists_only_unconfirmed_open_cash_delivery_orders(
    client: TestClient, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_admin(monkeypatch)
    _seed(
        fake_client,
        _order(ORDER_ID, created_at="2026-12-24T09:00:00+00:00"),
        _order(ORDER_B_ID, created_at="2026-12-24T08:00:00+00:00", delivery_fee_ngwee=5_000),
        _order(
            "32323232-3232-3232-3232-323232323232",
            cod_phone_confirmed_at="2026-12-24T09:30:00+00:00",
        ),
        _order("33333333-3333-3333-3333-333333333333", fulfilment="pickup"),
        _order("34343434-3434-3434-3434-343434343434", cod=False),
        _order("35353535-3535-3535-3535-353535353535", status="shipped"),
        _order("36363636-3636-3636-3636-363636363636", status="cancelled"),
    )

    fake_client.tables["order_items"].rows.extend(
        {"order_id": order_id, "qty": 2, "unit_price_ngwee": 10_000}
        for order_id in (ORDER_ID, ORDER_B_ID)
    )

    response = client.get("/admin/boards/cod-confirm-calls", headers=HEADERS)

    assert response.status_code == 200, response.text
    body = response.json()
    assert [row["order_id"] for row in body["items"]] == [ORDER_B_ID, ORDER_ID]  # oldest first
    assert body["has_more"] is False
    first = body["items"][0]
    assert first["vendor_display_name"] == "Chitenge House"
    assert first["total_ngwee"] == 25_000
    assert TYPED_PHONE not in response.text and "phone" not in first


def test_board_says_when_more_than_a_page_is_waiting(
    client: TestClient, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_admin(monkeypatch)
    orders = [
        _order(f"40000000-0000-0000-0000-{i:012d}", created_at=f"2026-12-24T09:{i:02d}:00+00:00")
        for i in range(26)
    ]
    _seed(fake_client, *orders)

    body = client.get("/admin/boards/cod-confirm-calls", headers=HEADERS).json()

    assert len(body["items"]) == 25
    assert body["has_more"] is True


@pytest.mark.parametrize(
    ("permissions", "status"),
    [
        (frozenset({"logistics.manage"}), 200),
        (frozenset({"finance.operate"}), 200),
        (frozenset({"finance.read"}), 403),
        (frozenset({"support.manage"}), 403),
    ],
)
def test_board_is_only_for_admins_who_can_confirm(
    client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    permissions: frozenset[str],
    status: int,
) -> None:
    _as_restricted(monkeypatch, permissions)
    _seed(fake_client, _order(ORDER_ID))

    assert client.get("/admin/boards/cod-confirm-calls", headers=HEADERS).status_code == status


def test_order_page_shows_the_checkout_phone_to_an_admin_who_can_confirm(
    client: TestClient, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_admin(monkeypatch)
    _seed(fake_client, _order(ORDER_ID))

    body = client.get(f"/admin/orders/{ORDER_ID}", headers=HEADERS).json()

    assert body["checkout_contact_phone"] == TYPED_PHONE
    assert body["customer_phone"] is None  # the profile has none: this is the only number


@pytest.mark.parametrize("permissions", [frozenset({"finance.read"})])
def test_order_page_hides_the_checkout_phone_from_admins_who_cannot_confirm(
    client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    permissions: frozenset[str],
) -> None:
    _as_restricted(monkeypatch, permissions)
    _seed(fake_client, _order(ORDER_ID))

    response = client.get(f"/admin/orders/{ORDER_ID}", headers=HEADERS)

    assert response.status_code == 200
    assert response.json()["checkout_contact_phone"] is None
    assert TYPED_PHONE not in response.text


def test_order_page_has_no_checkout_phone_on_an_online_paid_order(
    client: TestClient, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_admin(monkeypatch)
    _seed(fake_client, _order(ORDER_ID, cod=False))

    response = client.get(f"/admin/orders/{ORDER_ID}", headers=HEADERS)

    assert response.json()["checkout_contact_phone"] is None
    assert TYPED_PHONE not in response.text


def test_checkout_phone_is_not_returned_once_the_call_is_recorded(
    client: TestClient, fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_admin(monkeypatch)
    _seed(fake_client, _order(ORDER_ID, cod_phone_confirmed_at="2026-12-24T09:30:00+00:00"))

    response = client.get(f"/admin/orders/{ORDER_ID}", headers=HEADERS)

    assert response.json()["checkout_contact_phone"] is None
    assert TYPED_PHONE not in response.text
