"""Lane C-T4 / B2 A6: vendor B must not read or mutate vendor A's orders.

Each action expects HTTP 403 (or 404 where the API hides existence); order status
and order_events audit rows must remain unchanged. No Postgres or network.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient

USER_A_ID = "11111111-1111-1111-1111-111111111111"
USER_B_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
CUSTOMER_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
CHECKOUT_GROUP_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
TOKEN_B = "vendor-b-token"

HttpMethod = Literal["get", "post"]


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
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

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "insert"
        self._payload = payload
        return self

    def execute(self) -> MagicMock:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = str(uuid4())
            self._parent.rows.append(row)
            return MagicMock(data=[row], count=None)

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
        return rows


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "vendors": FakeTable(),
            "orders": FakeTable(),
            "order_items": FakeTable(),
            "order_events": FakeTable(),
            "payments": FakeTable(),
            "notification_outbox": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _seed_fixture(fake: FakeSupabaseClient, *, order_status: str = "confirmed") -> None:
    fake.tables["vendors"].rows.extend(
        [
            {
                "id": VENDOR_A_ID,
                "owner_user_id": USER_A_ID,
                "status": "active",
            },
            {
                "id": VENDOR_B_ID,
                "owner_user_id": USER_B_ID,
                "status": "active",
            },
        ]
    )
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_A_ID,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "vendor_id": VENDOR_A_ID,
            "customer_id": CUSTOMER_ID,
            "status": order_status,
            "fulfilment": "delivery",
            "cod": False,
            "delivery_fee_ngwee": 0,
            "created_at": "2026-07-10T00:00:00Z",
        }
    )
    fake.tables["payments"].rows.append(
        {
            "id": str(uuid4()),
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": "success",
        }
    )
    fake.tables["order_events"].rows.append(
        {
            "id": str(uuid4()),
            "order_id": ORDER_A_ID,
            "from_status": "placed",
            "to_status": order_status,
            "note": "seed audit row",
            "created_at": "2026-07-10T00:00:00Z",
            "actor": USER_A_ID,
        }
    )


def _build_vendor_b_client(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, FakeSupabaseClient]:
    fake = FakeSupabaseClient()
    _seed_fixture(fake)

    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_B_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda uid, service_client: frozenset({"vendor"}),
    )
    service_wrapper = MagicMock()
    service_wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: service_wrapper)

    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
    client = TestClient(app, raise_server_exceptions=False)
    return client, fake


def _order_snapshot(fake: FakeSupabaseClient) -> tuple[str, list[dict[str, Any]]]:
    order_row = next(row for row in fake.tables["orders"].rows if row["id"] == ORDER_A_ID)
    return str(order_row["status"]), deepcopy(fake.tables["order_events"].rows)


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN_B}"}


VendorOrderAction = tuple[str, HttpMethod, str, dict[str, Any] | None, str]


VENDOR_B_DENIED_ACTIONS: tuple[VendorOrderAction, ...] = (
    ("read", "get", f"/vendor/orders/{ORDER_A_ID}", None, "confirmed"),
    (
        "reject",
        "post",
        f"/vendor/orders/{ORDER_A_ID}/reject",
        {"reason": "Out of stock"},
        "placed",
    ),
    ("pack", "post", f"/vendor/orders/{ORDER_A_ID}/pack", None, "confirmed"),
    (
        "ship",
        "post",
        f"/vendor/orders/{ORDER_A_ID}/ship",
        {"tracking_note": "Rider John"},
        "processing",
    ),
    (
        "ready_for_collection",
        "post",
        f"/vendor/orders/{ORDER_A_ID}/ready-for-collection",
        None,
        "processing",
    ),
    (
        "ready_for_pickup",
        "post",
        f"/vendor/orders/{ORDER_A_ID}/ready-for-pickup",
        None,
        "processing",
    ),
)


@pytest.mark.parametrize(
    ("action_name", "method", "path", "json_body", "order_status"),
    VENDOR_B_DENIED_ACTIONS,
    ids=[action[0] for action in VENDOR_B_DENIED_ACTIONS],
)
def test_vendor_b_denied_on_vendor_a_order(
    monkeypatch: pytest.MonkeyPatch,
    action_name: str,
    method: HttpMethod,
    path: str,
    json_body: dict[str, Any] | None,
    order_status: str,
) -> None:
    """Vendor B cannot perform any lifecycle action on vendor A's order."""
    client, fake = _build_vendor_b_client(monkeypatch)
    for row in fake.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["status"] = order_status
            if action_name == "ready_for_pickup":
                row["fulfilment"] = "pickup"

    status_before, events_before = _order_snapshot(fake)
    headers = _auth_headers()

    with patch("app.routers.vendor_orders.transition_order") as mock_transition:
        if method == "get":
            response = client.get(path, headers=headers)
        elif json_body is None:
            response = client.post(path, headers=headers)
        else:
            response = client.post(path, headers=headers, json=json_body)

        assert response.status_code in {403, 404}, (
            f"{action_name}: expected 403/404, got {response.status_code} {response.text}"
        )
        if response.status_code == 403:
            assert response.json()["error"]["code"] == "forbidden"
        mock_transition.assert_not_called()

    status_after, events_after = _order_snapshot(fake)
    assert status_after == status_before
    assert events_after == events_before

    client.close()