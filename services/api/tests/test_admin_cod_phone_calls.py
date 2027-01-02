"""Cash order call: nobody answered, and taking a wrong confirmation back."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.orders import cod_phone_calls as calls
from fastapi.testclient import TestClient
from tests.test_admin_orders import (
    ADMIN_ID,
    ORDER_ID,
    VALID_TOKEN,
    FakeSupabaseClient,
    FakeTable,
    _mock_audit_insert,
    _mock_roles,
    _mock_verify,
)

HEADERS = {"Authorization": f"Bearer {VALID_TOKEN}"}
BASE = f"/admin/orders/{ORDER_ID}/cod"
CONFIRMED_AT = "2026-01-01T10:00:00+00:00"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, audit: list[dict[str, Any]]) -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    client.tables["dispatch_requests"] = FakeTable()
    client.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "cod": True,
            "status": "confirmed",
            "cod_phone_confirmed_at": None,
            "cod_phone_confirmed_by": None,
        }
    )

    # The real step runs on Postgres: test_cod_phone_undo_pg.py.
    def clear(order_id: str, *, confirmed_at: str, actor_id: str, **_: Any) -> dict[str, Any]:
        order = client.tables["orders"].rows[0]
        assert order_id == order["id"]
        jobs = client.tables["dispatch_requests"].rows
        found = {
            "cod_phone_confirmed_at": order["cod_phone_confirmed_at"],
            "cod_phone_confirmed_by": order["cod_phone_confirmed_by"],
            "same_confirmation": order["cod_phone_confirmed_at"] == confirmed_at,
            "still_open": order["status"] == "confirmed",
            "courier_booked": any(job["status"] == "accepted" for job in jobs),
        }
        found["cleared"] = bool(
            found["same_confirmation"] and found["still_open"] and not found["courier_booked"]
        )
        if found["cleared"]:
            before = {
                key: found[key] for key in ("cod_phone_confirmed_at", "cod_phone_confirmed_by")
            }
            audit.append({"action": calls.UNDO_ACTION, "actor": actor_id, "before": before})
            order.update(cod_phone_confirmed_at=None, cod_phone_confirmed_by=None)
        return found

    monkeypatch.setattr("app.services.orders.cod_phone_calls._clear_confirmation", clear)
    return client


@pytest.fixture
def audit(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    return _mock_audit_insert(monkeypatch)


@pytest.fixture
def http(
    fake: FakeSupabaseClient, audit: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    app = create_app()
    service = MagicMock()
    service.client = fake
    app.dependency_overrides[get_supabase_client] = lambda: service
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: service)
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _order(fake: FakeSupabaseClient) -> dict[str, Any]:
    return fake.tables["orders"].rows[0]


def test_no_answer_is_recorded_for_staff_only_and_counted(
    http: TestClient, fake: FakeSupabaseClient, audit: list[dict[str, Any]]
) -> None:
    for day in (1, 2):
        fake.tables["audit_log"].rows.append(
            {
                "entity_type": "order",
                "entity_id": ORDER_ID,
                "action": "admin.cod.phone_no_answer",
                "at": f"2026-01-0{day}T10:00:00+00:00",
            }
        )
    response = http.post(f"{BASE}/phone-no-answer", headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["no_answer_count"] == 2
    assert response.json()["last_no_answer_at"].startswith("2026-01-02T10:00:00")
    assert [row["action"] for row in audit] == ["admin.cod.phone_no_answer"]
    # The buyer and the shop can read the order's own history, so nothing goes there.
    assert fake.tables["order_events"].rows == []
    assert _order(fake)["cod_phone_confirmed_at"] is None
    assert http.get(f"{BASE}/phone-calls", headers=HEADERS).json() == response.json()


def test_undo_clears_the_confirmation_and_keeps_what_it_was(
    http: TestClient, fake: FakeSupabaseClient, audit: list[dict[str, Any]]
) -> None:
    _order(fake).update(cod_phone_confirmed_at=CONFIRMED_AT, cod_phone_confirmed_by=ADMIN_ID)
    response = http.post(f"{BASE}/undo-confirm-phone", headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["undone"] is True
    assert _order(fake)["cod_phone_confirmed_at"] is None
    assert _order(fake)["cod_phone_confirmed_by"] is None
    assert audit[0]["before"] == {
        "cod_phone_confirmed_at": CONFIRMED_AT,
        "cod_phone_confirmed_by": ADMIN_ID,
    }
    assert len(audit) == 1  # the locked step wrote it, so the route adds no second line
    # A second press changes nothing.
    assert http.post(f"{BASE}/undo-confirm-phone", headers=HEADERS).json()["undone"] is False
    assert audit[1]["before"] is None
    assert audit[1]["after"] == {"cod_phone_confirmed_at": None, "undone": False}


@pytest.mark.parametrize(
    ("change", "path", "code"),
    [
        ({"status": "shipped"}, "phone-no-answer", "cod_phone_call_too_late"),
        ({"status": "shipped"}, "undo-confirm-phone", "cod_phone_call_too_late"),
        ({"cod": False}, "undo-confirm-phone", "cod_phone_confirm_not_applicable"),
        ({}, "phone-no-answer", "cod_phone_already_confirmed"),
    ],
)
def test_refusals_change_and_record_nothing(
    http: TestClient,
    fake: FakeSupabaseClient,
    audit: list[dict[str, Any]],
    change: dict[str, Any],
    path: str,
    code: str,
) -> None:
    _order(fake).update({"cod_phone_confirmed_at": CONFIRMED_AT, **change})
    response = http.post(f"{BASE}/{path}", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == code
    assert _order(fake)["cod_phone_confirmed_at"] == CONFIRMED_AT
    assert audit == []


def test_a_late_undo_is_refused_when_the_order_was_confirmed_again(
    http: TestClient,
    fake: FakeSupabaseClient,
    audit: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _order(fake).update(cod_phone_confirmed_at=CONFIRMED_AT, cod_phone_confirmed_by=ADMIN_ID)
    clear = calls._clear_confirmation
    newer = "2026-01-01T11:00:00+00:00"

    def confirmed_again_first(order_id: str, **step: Any) -> dict[str, Any]:
        _order(fake)["cod_phone_confirmed_at"] = newer
        return clear(order_id, **step)

    monkeypatch.setattr(calls, "_clear_confirmation", confirmed_again_first)
    response = http.post(f"{BASE}/undo-confirm-phone", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "cod_phone_confirmed_again"
    assert _order(fake)["cod_phone_confirmed_at"] == newer
    assert audit == []


def test_undo_waits_until_the_courier_is_cancelled(
    http: TestClient, fake: FakeSupabaseClient, audit: list[dict[str, Any]]
) -> None:
    _order(fake)["cod_phone_confirmed_at"] = CONFIRMED_AT
    courier = {"order_id": ORDER_ID, "status": "accepted"}
    fake.tables["dispatch_requests"].rows.append(courier)
    response = http.post(f"{BASE}/undo-confirm-phone", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "cod_phone_undo_courier_booked"
    assert _order(fake)["cod_phone_confirmed_at"] == CONFIRMED_AT
    assert audit == []
    courier["status"] = "cancelled"
    assert http.post(f"{BASE}/undo-confirm-phone", headers=HEADERS).status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "phone-calls"), ("POST", "phone-no-answer"), ("POST", "undo-confirm-phone")],
)
def test_customers_and_staff_without_the_right_are_refused(
    http: TestClient,
    audit: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
) -> None:
    for role in ("customer", "rbac_reader"):
        _mock_roles(monkeypatch, {ADMIN_ID: frozenset({role})})
        for loader in ("load_admin_permissions", "load_custom_role_permissions"):
            monkeypatch.setattr(
                f"app.core.auth.{loader}", lambda _u, _s: frozenset({"products.manage"})
            )
        assert http.request(method, f"{BASE}/{path}", headers=HEADERS).status_code == 403
    assert audit == []


SHOP_ID = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"


def _own_shop(fake: FakeSupabaseClient) -> None:
    fake.tables["vendors"].rows.append({"id": SHOP_ID, "owner_user_id": ADMIN_ID})
    _order(fake)["vendor_id"] = SHOP_ID


@pytest.mark.parametrize("path", ["phone-no-answer", "undo-confirm-phone"])
def test_an_admin_cannot_handle_the_call_of_their_own_shop(
    http: TestClient, fake: FakeSupabaseClient, audit: list[dict[str, Any]], path: str
) -> None:
    _own_shop(fake)
    _order(fake)["cod_phone_confirmed_at"] = CONFIRMED_AT if path.startswith("undo") else None
    response = http.post(f"{BASE}/{path}", headers=HEADERS)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cod_phone_confirm_own_shop"
    assert audit == []
    assert _order(fake)["cod_phone_confirmed_at"] == (
        CONFIRMED_AT if path.startswith("undo") else None
    )


def test_an_admin_who_manages_the_shop_cannot_undo_its_confirmation(
    http: TestClient, fake: FakeSupabaseClient, audit: list[dict[str, Any]]
) -> None:
    rows = {
        "vendors": {"id": SHOP_ID, "owner_user_id": "someone-else", "business_id": "b-1"},
        "vendor_businesses": {"id": "b-1", "owner_user_id": "someone-else"},
        "vendor_business_staff": {"business_id": "b-1", "user_id": ADMIN_ID, "status": "active"},
    }
    for name, row in rows.items():
        fake.tables.setdefault(name, FakeTable()).rows.append(row)
    _order(fake).update(vendor_id=SHOP_ID, cod_phone_confirmed_at=CONFIRMED_AT)
    response = http.post(f"{BASE}/undo-confirm-phone", headers=HEADERS)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cod_phone_confirm_own_shop"
    assert _order(fake)["cod_phone_confirmed_at"] == CONFIRMED_AT
    assert audit == []


@pytest.mark.parametrize("path", ["phone-no-answer", "undo-confirm-phone"])
def test_a_superadmin_may_handle_the_call_of_their_own_shop(
    http: TestClient,
    fake: FakeSupabaseClient,
    audit: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    path: str,
) -> None:
    _own_shop(fake)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin", "superadmin"})})
    _order(fake)["cod_phone_confirmed_at"] = CONFIRMED_AT if path.startswith("undo") else None
    assert http.post(f"{BASE}/{path}", headers=HEADERS).status_code == 200
    assert len(audit) == 1


def test_another_admin_may_handle_a_shop_they_do_not_own(
    http: TestClient, fake: FakeSupabaseClient
) -> None:
    fake.tables["vendors"].rows.append({"id": SHOP_ID, "owner_user_id": "someone-else"})
    _order(fake)["vendor_id"] = SHOP_ID
    assert http.post(f"{BASE}/phone-no-answer", headers=HEADERS).status_code == 200
