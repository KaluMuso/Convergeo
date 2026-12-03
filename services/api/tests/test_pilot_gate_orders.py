"""POST /orders: a cart holding event tickets is refused while events_live is OFF."""

from __future__ import annotations

from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
SESSION_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
BODY = {
    "session_id": SESSION_ID,
    "idempotency_key": "-".join(["test", "order", "0001", "0002"]),
    "method": "cod",
}


class _Query:
    def __init__(self, data: Any) -> None:
        self._data = data

    def __getattr__(self, _name: str) -> Any:
        return lambda *a, **k: self

    def execute(self) -> Any:
        return SimpleNamespace(data=self._data)


class _Client:
    def __init__(self, *, events_live: bool) -> None:
        self.events_live = events_live

    def table(self, name: str) -> _Query:
        if name == "feature_flags":
            return _Query({"enabled": self.events_live})
        if name == "checkout_groups":
            return _Query(
                {
                    "total_ngwee": 10_000,
                    "fulfilment_choices": [
                        {
                            "vendor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                            "fulfilment": "pickup",
                            "delivery_zone": None,
                        }
                    ],
                }
            )
        return _Query([])


@pytest.fixture
def make_client() -> Generator[Any, None, None]:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=CUSTOMER_ID, roles=frozenset({"customer"}), token="test-token"
    )

    def build(*, events_live: bool) -> TestClient:
        service = SimpleNamespace(client=_Client(events_live=events_live))
        app.dependency_overrides[get_supabase_client] = lambda: service
        return TestClient(app, raise_server_exceptions=False)

    yield build
    app.dependency_overrides.clear()


def _post(http: TestClient) -> Any:
    ro = "app.routers.orders_create."
    ticket_line = MagicMock()
    with (
        patch(ro + "_ensure_session_active"),
        patch(ro + "replay_if_completed", return_value=None),
        patch(ro + "_load_cod_cap_ngwee", return_value=50_000),
        # This file tests the pilot gate; the COD verified-phone gate has its own tests.
        patch(ro + "require_verified_phone_for_cod"),
        patch(ro + "get_user_client", return_value=MagicMock()),
        patch(ro + "_fetch_active_cart_by_user", return_value={"id": "cart-1"}),
        patch(ro + "_fetch_cart_items", return_value=[]),
        patch(ro + "load_cart_ticket_lines", return_value=[ticket_line]),
        patch(ro + "require_purchasable", side_effect=RuntimeError("past the gate")),
    ):
        return http.post("/orders", json=BODY)


def test_orders_with_tickets_refused_while_events_coming_soon(make_client: Any) -> None:
    response = _post(make_client(events_live=False))
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "pilot.coming_soon"


def test_orders_with_tickets_pass_the_gate_when_events_live(make_client: Any) -> None:
    response = _post(make_client(events_live=True))
    # Not refused by the pilot gate: the stub past it raises, which is a 500.
    assert response.status_code != 403
    assert response.json().get("error", {}).get("code") != "pilot.coming_soon"
