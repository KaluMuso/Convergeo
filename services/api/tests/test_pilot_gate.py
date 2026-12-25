"""Pilot gate: services and events are "coming soon" (server-side) until the flags are ON."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.services.pilot_gate import (
    EVENTS_LIVE_FLAG,
    SERVICES_BOOK_NOW_FLAG,
    SERVICES_DIRECT_QUOTES_FLAG,
    SERVICES_FREE_REQUESTS_FLAG,
    SERVICES_LIVE_FLAG,
    events_live,
    require_events_live,
    require_service_way,
    require_services_live,
    service_way_open,
    services_live,
)
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
UUID = "b0000000-0000-4000-8000-000000000001"
IDEM = "-".join(["test", "booking", "0001", "0002"])  # not a credential


class _Flags:
    """service-role client whose ``feature_flags`` table holds ``flags``."""

    def __init__(self, flags: dict[str, bool] | Exception) -> None:
        self.client = MagicMock()
        chain = self.client.table.return_value.select.return_value.eq
        state: dict[str, str] = {}

        def eq(_col: str, value: str) -> MagicMock:
            state["flag"] = value
            result: MagicMock = chain.return_value
            return result

        def execute() -> MagicMock:
            if isinstance(flags, Exception):
                raise flags
            name = state["flag"]
            return MagicMock(data={"enabled": flags[name]} if name in flags else None)

        chain.side_effect = eq
        chain.return_value.maybe_single.return_value.execute.side_effect = execute


def test_flags_default_off_when_row_missing_or_unreadable() -> None:
    assert services_live(_Flags({})) is False
    assert events_live(_Flags({})) is False
    assert services_live(_Flags(RuntimeError("db down"))) is False
    assert events_live(_Flags(RuntimeError("db down"))) is False


def test_flags_are_independent() -> None:
    client = _Flags({SERVICES_LIVE_FLAG: True, EVENTS_LIVE_FLAG: False})
    assert services_live(client) is True
    assert events_live(client) is False


def test_require_raises_coming_soon_403_with_message_key() -> None:
    with pytest.raises(AppError) as services:
        require_services_live(_Flags({}))
    assert services.value.code == "pilot.coming_soon"
    assert services.value.http_status == 403
    assert services.value.details["message_key"] == "common.servicesComingSoon"
    with pytest.raises(AppError) as events:
        require_events_live(_Flags({}))
    assert events.value.details["message_key"] == "common.eventsComingSoon"


def test_each_way_to_get_a_service_needs_both_switches() -> None:
    ways = (SERVICES_BOOK_NOW_FLAG, SERVICES_FREE_REQUESTS_FLAG, SERVICES_DIRECT_QUOTES_FLAG)
    for way in ways:
        assert service_way_open(_Flags({SERVICES_LIVE_FLAG: True, way: True}), way) is True
        assert service_way_open(_Flags({SERVICES_LIVE_FLAG: False, way: True}), way) is False
        others_on = {SERVICES_LIVE_FLAG: True} | {other: other != way for other in ways}
        assert service_way_open(_Flags(others_on), way) is False
        with pytest.raises(AppError) as closed:
            require_service_way(_Flags(others_on), way)
        assert closed.value.code == "pilot.coming_soon"
        assert closed.value.details["flag"] == way
        require_service_way(_Flags({SERVICES_LIVE_FLAG: True, way: True}), way)


def test_require_passes_when_flag_on() -> None:
    require_services_live(_Flags({SERVICES_LIVE_FLAG: True}))
    require_events_live(_Flags({EVENTS_LIVE_FLAG: True}))


def _client(flags: dict[str, bool]) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=USER_ID, roles=frozenset({"customer"}), token="test-token"
    )
    app.dependency_overrides[get_supabase_client] = lambda: _Flags(flags)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", f"/services/{UUID}/book", {"idempotency_key": IDEM}),
        ("post", f"/services/{UUID}/request-free", {"idempotency_key": IDEM}),
        (
            "post",
            "/jobs",
            {
                "category": "home_services",
                "description": "Fix my leaking tap please, urgent",
                "service_area": "Kabulonga",
                "budget_band": "flexible",
            },
        ),
        ("post", f"/jobs/{UUID}/quotes/{UUID}/accept", {"amount_ngwee": 100}),
        ("post", "/rfq", {"service_id": UUID, "requested_details": "Need a quote for painting"}),
        (
            "post",
            "/cart/tickets",
            {"instance_id": UUID, "ticket_type_id": UUID, "qty": 1},
        ),
        ("post", "/tickets/checkout", {"instance_id": UUID, "ticket_type_id": UUID, "qty": 1}),
        ("post", "/tickets/rsvp", {"instance_id": UUID, "ticket_type_id": UUID, "qty": 1}),
    ],
)
def test_entry_points_refuse_while_coming_soon(
    method: str, path: str, body: dict[str, Any]
) -> None:
    response = getattr(_client({}), method)(path, json=body)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "pilot.coming_soon"


@pytest.mark.parametrize(
    ("way", "path", "body"),
    [
        (SERVICES_BOOK_NOW_FLAG, f"/services/{UUID}/book", {"idempotency_key": IDEM}),
        (SERVICES_FREE_REQUESTS_FLAG, f"/services/{UUID}/request-free", {"idempotency_key": IDEM}),
        (SERVICES_DIRECT_QUOTES_FLAG, "/rfq", {"service_id": UUID, "requested_details": "Paint"}),
    ],
)
def test_each_way_needs_its_own_switch(way: str, path: str, body: dict[str, Any]) -> None:
    ways = (SERVICES_BOOK_NOW_FLAG, SERVICES_FREE_REQUESTS_FLAG, SERVICES_DIRECT_QUOTES_FLAG)
    flags = {SERVICES_LIVE_FLAG: True} | {other: other != way for other in ways}
    error = _client(flags).post(path, json=body).json()["error"]
    assert (error["code"], error["details"]["flag"]) == ("pilot.coming_soon", way)


def test_flipping_the_flag_lets_requests_through_the_gate() -> None:
    response = _client({EVENTS_LIVE_FLAG: True}).post(
        "/cart/tickets", json={"instance_id": UUID, "ticket_type_id": UUID, "qty": 1}
    )
    assert response.json().get("error", {}).get("code") != "pilot.coming_soon"
    # Events flag does not open services.
    response = _client({EVENTS_LIVE_FLAG: True}).post(
        f"/services/{UUID}/book", json={"idempotency_key": IDEM}
    )
    assert response.status_code == 403


@pytest.mark.parametrize("path", ["/tickets/checkout", "/tickets/rsvp"])
def test_direct_ticket_routes_open_only_when_events_live(path: str) -> None:
    body = {"instance_id": UUID, "ticket_type_id": UUID, "qty": 1}
    assert _client({}).post(path, json=body).status_code == 403
    assert _client({SERVICES_LIVE_FLAG: True}).post(path, json=body).status_code == 403
    opened = _client({EVENTS_LIVE_FLAG: True}).post(path, json=body)
    assert opened.json().get("error", {}).get("code") != "pilot.coming_soon"
