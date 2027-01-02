"""Returns board: what an admin needs to answer a return, and the buyer's photos."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient
from tests.test_admin_disputes import (
    ADMIN_ID,
    CUSTOMER_ID,
    ORDER_ID,
    VALID_TOKEN,
    VENDOR_ID,
    FakeSupabaseClient,
    FakeTable,
    _mock_roles,
    _mock_verify,
)

HEADERS = {"Authorization": f"Bearer {VALID_TOKEN}"}
READER_ID = "99999999-9999-9999-9999-999999999999"
OLD, NEW, DONE = (f"{n}0000000-0000-4000-8000-000000000001" for n in "abc")
PHOTO = f"orders/{CUSTOMER_ID}/{ORDER_ID}/evidence-1.jpg"
FOREIGN_PHOTO = f"orders/{READER_ID}/{ORDER_ID}/evidence-2.jpg"


def _return(
    return_id: str, status: str, hours: int, paths: list[str], lane: int = 1
) -> dict[str, Any]:
    return {
        "id": return_id,
        "status": status,
        "lane": lane,
        "evidence_paths": paths,
        "created_at": (datetime.now(UTC) - timedelta(hours=hours)).isoformat(),
        "order_items": {
            "order_id": ORDER_ID,
            "title_snapshot": "Kettle",
            "qty": 2,
            "unit_price_ngwee": 15_000,
        },
    }


@pytest.fixture
def fake() -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    client.tables["returns"] = FakeTable()
    client.tables["returns"].rows = [
        _return(NEW, "requested", 1, []),
        _return(OLD, "requested", 50, [PHOTO, FOREIGN_PHOTO]),
        _return(DONE, "completed", 90, [PHOTO]),
    ]
    client.tables["orders"].rows = [
        {"id": ORDER_ID, "customer_id": CUSTOMER_ID, "vendor_id": VENDOR_ID}
    ]
    client.tables["profiles"].rows = [
        {"id": CUSTOMER_ID, "phone": "+260971234567", "display_name": "Mwila"}
    ]
    client.tables["vendors"].rows = [{"id": VENDOR_ID, "display_name": "Chitenge House"}]
    return client


@pytest.fixture
def http(
    fake: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    app = create_app()
    wrapper = MagicMock()
    wrapper.client = fake
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: wrapper)
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _restrict(monkeypatch: pytest.MonkeyPatch, *permissions: str) -> None:
    _mock_verify(monkeypatch, READER_ID)
    _mock_roles(monkeypatch, {READER_ID: frozenset({"rbac_returns"})})
    for loader in (
        "auth.load_admin_permissions",
        "auth.load_custom_role_permissions",
        "admin_pii.load_admin_permissions",
    ):
        monkeypatch.setattr(f"app.core.{loader}", lambda _u, _s: frozenset(permissions))


def test_board_shows_who_what_and_how_long_oldest_first(http: TestClient) -> None:
    response = http.get("/admin/boards/returns", headers=HEADERS)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [item["id"] for item in items] == [OLD, NEW]
    old = items[0]
    assert old["sla_badge"] == "overdue"
    assert old["item_total_ngwee"] == 30_000
    assert old["photo_count"] == 2
    assert old["customer_display_name"] == "Mwila"
    assert old["customer_phone"] == "+260971234567"
    assert old["vendor_display_name"] == "Chitenge House"
    assert items[1]["sla_badge"] == "on_track"
    # Photo links are only made when someone asks for them.
    assert "signed_url" not in response.text and PHOTO not in response.text


def test_only_a_return_the_shop_must_answer_has_a_clock_and_comes_first(
    http: TestClient, fake: FakeSupabaseClient
) -> None:
    approved, changed_mind = (f"{n}0000000-0000-4000-8000-000000000001" for n in "ef")
    fake.tables["returns"].rows += [
        _return(changed_mind, "requested", 200, [], lane=2),
        _return(approved, "approved", 100, []),
    ]
    items = http.get("/admin/boards/returns", headers=HEADERS).json()["items"]
    assert [(item["id"], item["sla_badge"]) for item in items] == [
        (OLD, "overdue"),
        (NEW, "on_track"),
        (approved, None),
        (changed_mind, None),
    ]


def test_admin_who_cannot_contact_buyers_sees_only_the_last_four_digits(
    http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _restrict(monkeypatch, "finance.read")
    response = http.get("/admin/boards/returns", headers=HEADERS)
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["customer_phone"] == "••••4567"
    assert "971234567" not in response.text


def test_photos_are_signed_only_for_the_buyers_own_order(http: TestClient) -> None:
    response = http.get(f"/admin/boards/returns/{OLD}/photos", headers=HEADERS)
    assert response.status_code == 200, response.text
    links = {photo["path"]: photo["signed_url"] for photo in response.json()["photos"]}
    assert links[PHOTO]
    assert links[FOREIGN_PHOTO] is None


def test_unknown_return_is_not_found(http: TestClient) -> None:
    missing = "d0000000-0000-4000-8000-000000000001"
    response = http.get(f"/admin/boards/returns/{missing}/photos", headers=HEADERS)
    assert response.status_code == 404


@pytest.mark.parametrize("path", ["/admin/boards/returns", f"/admin/boards/returns/{OLD}/photos"])
def test_other_staff_are_refused(
    http: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    _restrict(monkeypatch, "products.manage")
    assert http.get(path, headers=HEADERS).status_code == 403
