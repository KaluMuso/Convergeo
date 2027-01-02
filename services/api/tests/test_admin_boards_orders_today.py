"""Read-only board: today's orders (Lusaka day)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.admin_dashboards import OrdersByStatusOut
from fastapi.testclient import TestClient

USER = "00000000-0000-0000-0000-0000000000a1"
TOKEN = {"Authorization": "Bearer valid.jwt.token"}
ORDER_ID = "00000000-0000-0000-0000-000000000003"
VENDOR_ID = "00000000-0000-0000-0000-0000000000v1"

_TABLE_COLUMNS: dict[str, frozenset[str]] = {
    "orders": frozenset(
        {
            "id",
            "status",
            "created_at",
            "vendor_id",
            "delivery_fee_ngwee",
            "customer_id",
            "coupon_discount_ngwee",
            "platform_fee_ngwee",
        }
    ),
    "vendors": frozenset({"id", "display_name"}),
    "order_items": frozenset({"id", "order_id", "qty", "unit_price_ngwee"}),
}


def _validate_select(table: str, columns: str) -> None:
    if columns.strip() == "*":
        return
    allowed = _TABLE_COLUMNS.get(table)
    if allowed is None:
        return
    for name in (part.strip() for part in columns.split(",")):
        if name and name not in allowed:
            raise RuntimeError(f"column {table}.{name} does not exist")


class FakeQuery:
    def __init__(self, table: str, store: dict[str, list[dict[str, Any]]]) -> None:
        self._table = table
        self._store = store
        self._columns = "*"
        self._in_filters: list[tuple[str, list[Any]]] = []
        self._range: tuple[int, int] | None = None

    def range(self, start: int, end: int) -> FakeQuery:
        self._range = (start, end)
        return self

    def select(self, columns: str, **_kwargs: Any) -> FakeQuery:
        _validate_select(self._table, columns)
        self._columns = columns
        return self

    def gte(self, _column: str, _value: Any) -> FakeQuery:
        return self

    def lt(self, _column: str, _value: Any) -> FakeQuery:
        return self

    def order(self, _column: str, **_kwargs: Any) -> FakeQuery:
        return self

    def limit(self, _count: int) -> FakeQuery:
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._in_filters.append((column, values))
        return self

    def eq(self, _column: str, _value: Any) -> FakeQuery:
        return self

    def execute(self) -> MagicMock:
        rows = list(self._store.get(self._table, []))
        for column, values in self._in_filters:
            allowed = set(values)
            rows = [row for row in rows if row.get(column) in allowed]
        if self._range is not None:
            rows = rows[self._range[0] : self._range[1] + 1]
        if self._columns.strip() != "*":
            keys = [part.strip() for part in self._columns.split(",") if part.strip()]
            rows = [{key: row[key] for key in keys if key in row} for row in rows]
        return MagicMock(data=rows)


class FakeClient:
    def __init__(self) -> None:
        self.client = self
        self._data: dict[str, list[dict[str, Any]]] = {
            "orders": [
                {
                    "id": ORDER_ID,
                    "status": "placed",
                    "created_at": datetime.now(UTC).isoformat(),
                    "delivery_fee_ngwee": 2_000,
                    "vendor_id": VENDOR_ID,
                }
            ],
            "vendors": [{"id": VENDOR_ID, "display_name": "Shop A"}],
            "order_items": [
                {"order_id": ORDER_ID, "qty": 4, "unit_price_ngwee": 2_000},
            ],
        }

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(name, self._data)


@pytest.fixture
def api_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    fake = FakeClient()
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda user_id, service_client: frozenset({"rbac_finance"}),
    )
    monkeypatch.setattr(
        "app.core.auth.load_admin_permissions",
        lambda user, client: frozenset({"finance.read"}),
    )
    monkeypatch.setattr(
        "app.core.auth.load_custom_role_permissions",
        lambda user, client: frozenset({"finance.read"}),
    )
    monkeypatch.setattr(
        "app.routers.admin_boards_orders_today._orders_today_by_status",
        lambda: OrdersByStatusOut(
            placed=1,
            confirmed=0,
            processing=0,
            ready=0,
            shipped=0,
            delivered=0,
            completed=0,
            cancelled=0,
        ),
    )
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: fake
    return TestClient(app, raise_server_exceptions=False)


def test_orders_today_board_returns_shape(api_client: TestClient) -> None:
    response = api_client.get("/admin/boards/orders-today", headers=TOKEN)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["by_status"]["placed"] == 1
    assert len(body["orders"]) == 1
    assert body["orders"][0]["vendor_display_name"] == "Shop A"
    assert body["orders"][0]["total_ngwee"] == 10_000


def test_fake_rejects_unknown_order_columns() -> None:
    with pytest.raises(RuntimeError, match="column orders.total_ngwee does not exist"):
        FakeClient().table("orders").select("id, total_ngwee")


def test_orders_today_total_is_amount_charged(api_client: TestClient) -> None:
    """Coupon discount is subtracted and a buyer-paid ticket fee is added (as at checkout)."""
    fake = cast(Any, api_client.app).dependency_overrides[get_supabase_client]()
    fake._data["orders"][0]["coupon_discount_ngwee"] = 1_500
    fake._data["orders"][0]["platform_fee_ngwee"] = 300
    response = api_client.get("/admin/boards/orders-today", headers=TOKEN)
    assert response.status_code == 200, response.text
    # items 8_000 + delivery 2_000 - coupon 1_500 + fee 300
    assert response.json()["orders"][0]["total_ngwee"] == 8_800


def test_orders_today_total_never_negative(api_client: TestClient) -> None:
    fake = cast(Any, api_client.app).dependency_overrides[get_supabase_client]()
    fake._data["orders"][0]["coupon_discount_ngwee"] = 50_000
    response = api_client.get("/admin/boards/orders-today", headers=TOKEN)
    assert response.json()["orders"][0]["total_ngwee"] == 0


def test_orders_today_items_are_paged_past_the_row_cap(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More than one page of item rows must all be counted (PostgREST max_rows)."""
    from app.routers import admin_boards_orders_today as mod

    monkeypatch.setattr(mod, "_ITEMS_PAGE_SIZE", 2)
    fake = cast(Any, api_client.app).dependency_overrides[get_supabase_client]()
    fake._data["order_items"] = [
        {"id": str(i), "order_id": ORDER_ID, "qty": 1, "unit_price_ngwee": 1_000} for i in range(5)
    ]
    response = api_client.get("/admin/boards/orders-today", headers=TOKEN)
    assert response.status_code == 200, response.text
    # 5 x 1_000 items + 2_000 delivery
    assert response.json()["orders"][0]["total_ngwee"] == 7_000
