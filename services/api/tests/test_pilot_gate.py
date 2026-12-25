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
    PAID_TICKETS_LIVE_FLAG,
    SERVICES_LIVE_FLAG,
    events_live,
    paid_tickets_live,
    require_events_live,
    require_paid_tickets_live,
    require_services_live,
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


def test_require_passes_when_flag_on() -> None:
    require_services_live(_Flags({SERVICES_LIVE_FLAG: True}))
    require_events_live(_Flags({EVENTS_LIVE_FLAG: True}))


@pytest.mark.parametrize(
    ("flags", "open_"),
    [
        ({}, False),
        ({EVENTS_LIVE_FLAG: True}, False),
        ({PAID_TICKETS_LIVE_FLAG: True}, False),
        ({EVENTS_LIVE_FLAG: True, PAID_TICKETS_LIVE_FLAG: False}, False),
        ({EVENTS_LIVE_FLAG: True, PAID_TICKETS_LIVE_FLAG: True}, True),
    ],
)
def test_paid_tickets_need_both_switches(flags: dict[str, bool], open_: bool) -> None:
    assert paid_tickets_live(_Flags(flags)) is open_
    if open_:
        require_paid_tickets_live(_Flags(flags))
        return
    with pytest.raises(AppError) as refused:
        require_paid_tickets_live(_Flags(flags))
    assert refused.value.code == "pilot.coming_soon"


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
        ("post", f"/jobs/{UUID}/quotes/{UUID}/accept", {}),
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


TICKET_BODY = {"instance_id": UUID, "ticket_type_id": UUID, "qty": 1}


def _refused(flags: dict[str, bool], path: str, body: dict[str, Any]) -> bool:
    error = _client(flags).post(path, json=body).json().get("error", {})
    return bool(error.get("code") == "pilot.coming_soon")


def test_free_tickets_open_before_paid_ones() -> None:
    free_only = {EVENTS_LIVE_FLAG: True}
    assert not _refused(free_only, "/tickets/rsvp", TICKET_BODY)
    assert _refused(free_only, "/cart/tickets", TICKET_BODY)
    assert _refused(free_only, "/tickets/checkout", TICKET_BODY)


@pytest.mark.parametrize("path", ["/cart/tickets", "/tickets/checkout", "/tickets/rsvp"])
def test_both_switches_open_every_ticket_route_and_nothing_else(path: str) -> None:
    both = {EVENTS_LIVE_FLAG: True, PAID_TICKETS_LIVE_FLAG: True}
    assert not _refused(both, path, TICKET_BODY)
    assert _refused({SERVICES_LIVE_FLAG: True}, path, TICKET_BODY)
    assert _refused(both, f"/services/{UUID}/book", {"idempotency_key": IDEM})
