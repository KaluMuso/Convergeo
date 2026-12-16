"""#1602: GET /returns/preview (lane 1) says when the item already has an open return.

Postgres-free: the service layer is patched; the router's own ``returns`` lookup is faked.
"""

from __future__ import annotations

from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient

OWNER = "11111111-1111-1111-1111-111111111111"
ITEM_ID = "c0000000-0000-0000-0000-000000000001"
PREVIEW = {
    "order_id": "d0000000-0000-0000-0000-000000000001",
    "within_window": True,
    "fee_breakdown": {"item_ngwee": 30000, "delivery_ngwee": 4500, "total_ngwee": 34500},
}


def _client_with_returns(rows: list[dict[str, Any]]) -> MagicMock:
    wrapper = MagicMock()
    chain = wrapper.client.table.return_value
    for name in ("select", "eq", "in_", "limit"):
        getattr(chain, name).return_value = chain
    chain.execute.return_value = SimpleNamespace(data=rows)
    return wrapper


@pytest.fixture
def make_api() -> Generator[Any, None, None]:
    with (
        patch(
            "app.core.auth.verify_supabase_jwt",
            side_effect=lambda token, settings: {"sub": OWNER, "exp": 9_999_999_999},
        ),
        patch("app.core.auth._load_user_roles", return_value=frozenset({"customer"})),
        patch("app.routers.returns.lane1_service.preview_lane1_breakdown", return_value=PREVIEW),
        patch("app.routers.returns.assert_not_offer_gift"),
    ):

        def build(rows: list[dict[str, Any]]) -> TestClient:
            app = create_app()
            wrapper = _client_with_returns(rows)
            app.dependency_overrides[get_supabase_client] = lambda: wrapper
            return TestClient(app, raise_server_exceptions=False)

        yield build


def _get(client: TestClient) -> dict[str, Any]:
    response = client.get(
        "/returns/preview",
        headers={"Authorization": "Bearer tok"},
        params={"order_item_id": ITEM_ID, "lane": 1},
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_open_return_status_is_reported(make_api: Any) -> None:
    assert _get(make_api([{"status": "requested"}]))["open_return_status"] == "requested"


def test_no_open_return_is_null(make_api: Any) -> None:
    assert _get(make_api([]))["open_return_status"] is None
