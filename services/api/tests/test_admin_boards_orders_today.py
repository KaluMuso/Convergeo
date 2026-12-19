"""Read-only board: today's orders (Lusaka day)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.admin_dashboards import OrdersByStatusOut
from fastapi.testclient import TestClient

USER = "00000000-0000-0000-0000-0000000000a1"
TOKEN = {"Authorization": "Bearer valid.jwt.token"}


class FakeClient:
    def __init__(self) -> None:
        self.client = self
        self._orders = [
            {
                "id": "00000000-0000-0000-0000-000000000003",
                "status": "placed",
                "created_at": datetime.now(UTC).isoformat(),
                "total_ngwee": 10_000,
                "vendor_id": "00000000-0000-0000-0000-0000000000v1",
            }
        ]
        self._vendors = [
            {"id": "00000000-0000-0000-0000-0000000000v1", "display_name": "Shop A"}
        ]

    def table(self, name: str) -> Any:
        fake = self
        query = MagicMock()
        for method in ("select", "gte", "lt", "order", "limit", "in_", "eq"):
            getattr(query, method).return_value = query

        def execute() -> Any:
            data: list[dict[str, Any]]
            if name == "orders":
                data = fake._orders
            elif name == "vendors":
                data = fake._vendors
            else:
                data = []
            return MagicMock(data=data)

        query.execute.side_effect = execute
        return query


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