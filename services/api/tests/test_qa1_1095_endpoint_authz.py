"""QA-1 Q1-004 (#1095): authz / IDOR / input / ngwee tests for three endpoints.

Covers, with no Postgres or network (fake Supabase client + patched SQL runner):
  * POST /tickets/verify/override
  * GET  /returns/preview
  * GET  /vendor/payouts/statement
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers.returns import preview_return
from app.services.db import SqlResult
from app.services.events.high_value import ID_CHECK_THRESHOLD_NGWEE
from fastapi import FastAPI
from fastapi.testclient import TestClient

# --------------------------------------------------------------------------- #
# Shared fake Supabase client
# --------------------------------------------------------------------------- #

CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B = "22222222-2222-2222-2222-222222222222"
OWNER_A = "33333333-3333-3333-3333-333333333333"
OWNER_B = "44444444-4444-4444-4444-444444444444"
DOOR_USER = "55555555-5555-5555-5555-555555555555"
MANAGER_USER = "66666666-6666-6666-6666-666666666666"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
EVENT_A = "e0000000-0000-0000-0000-00000000000a"
EVENT_A2 = "e0000000-0000-0000-0000-0000000000a2"
EVENT_B = "e0000000-0000-0000-0000-00000000000b"
INSTANCE_A = "e1000000-0000-0000-0000-00000000000a"
INSTANCE_B = "e1000000-0000-0000-0000-00000000000b"
TICKET_A = "a1000000-0000-0000-0000-00000000000a"
TICKET_B = "a1000000-0000-0000-0000-00000000000b"
TICKET_MISSING = "a1000000-0000-0000-0000-0000000000ff"
ORDER_A = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_ITEM_A = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
ITEM_NGWEE = 100_000
DELIVERY_NGWEE = 5_000


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._filters: list[tuple[str, Any]] = []
        self._in_filters: list[tuple[str, list[Any]]] = []
        self._single = False
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append((column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> _Query:
        self._in_filters.append((column, list(values)))
        return self

    def is_(self, column: str, value: Any) -> _Query:
        self._filters.append((column, None if value == "null" else value))
        return self

    def order(self, column: str, *, desc: bool = False) -> _Query:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> _Query:
        self._limit = count
        return self

    def maybe_single(self) -> _Query:
        self._single = True
        return self

    def execute(self) -> MagicMock:
        rows = [
            r
            for r in self._rows
            if all(r.get(c) == v for c, v in self._filters)
            and all(r.get(c) in vs for c, vs in self._in_filters)
        ]
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda r: r.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class _Table:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return _Query(self.rows)


class FakeSupabase:
    def __init__(self) -> None:
        self.tables: dict[str, _Table] = {}
        self.rate_allowed = True

    def table(self, name: str) -> _Table:
        return self.tables.setdefault(name, _Table())

    def rpc(self, _fn: str, _params: dict[str, Any]) -> MagicMock:
        allowed = self.rate_allowed
        payload = MagicMock(data=[{"allowed": allowed, "retry_after_seconds": 0 if allowed else 7}])
        return MagicMock(execute=MagicMock(return_value=payload))


class _Wrapper:
    def __init__(self, client: FakeSupabase) -> None:
        self.client = client


_APP: list[FastAPI] = []


def _shared_app() -> FastAPI:
    """Build the app once per module (create_app is slow); overrides are reset per client."""
    if not _APP:
        _APP.append(create_app())
    return _APP[0]


def _make_client(
    fake: FakeSupabase,
    *,
    user_id: str | None,
    roles: frozenset[str] = frozenset(),
) -> TestClient:
    """Authenticated client when ``user_id`` is given; otherwise no auth override."""
    app = _shared_app()
    app.dependency_overrides.clear()

    def _service() -> _Wrapper:
        return _Wrapper(fake)

    app.dependency_overrides[get_supabase_client] = _service
    if user_id is not None:

        async def _user() -> CurrentUser:
            return CurrentUser(id=user_id, roles=roles, token="test-not-a-real-token-000")

        app.dependency_overrides[get_current_user] = _user
    return TestClient(app, raise_server_exceptions=False)


def _error_code(response: Any) -> str:
    body = response.json()
    return str(body.get("code") or body.get("error", {}).get("code") or "")


# --------------------------------------------------------------------------- #
# 1. POST /tickets/verify/override
# --------------------------------------------------------------------------- #

TICKETS_SQL = "app.routers.ticket_verify.run_sql_script"
CHECKED_IN_AT = "2026-11-30T10:00:00+00:00"


class FakeTicketDb:
    """Script-aware stand-in for ``run_sql_script`` over an in-memory ticket map."""

    def __init__(self) -> None:
        self.tickets: dict[str, dict[str, Any]] = {}
        self.scripts: list[str] = []

    def add(
        self,
        ticket_id: str,
        *,
        vendor_id: str,
        event_id: str,
        instance_id: str,
        status: str = "issued",
        event_status: str = "published",
        order_item_id: str | None = "ffffffff-ffff-ffff-ffff-ffffffffffff",
        price_ngwee: int = 20_000,
        id_check_enabled: bool = False,
    ) -> None:
        self.tickets[ticket_id] = {
            "ticket_id": ticket_id,
            "status": status,
            "order_item_id": order_item_id,
            "qr_secret": "test-not-a-real-token-000",
            "pin_hash": None,
            "checked_in_at": None,
            "organiser_vendor_id": vendor_id,
            "event_id": event_id,
            "instance_id": instance_id,
            "event_status": event_status,
            "holder_name": "Chanda Mwansa",
            "ticket_type_name": "General Admission",
            "event_title": "Test Festival",
            "ticket_price_ngwee": price_ngwee,
            "id_check_enabled": id_check_enabled,
        }

    def run(self, script: str) -> SqlResult:
        self.scripts.append(script)
        match = re.search(r"([0-9a-f-]{36})'::uuid", script)
        if "json_build_object" in script and "FROM public.tickets t" in script:
            assert match is not None
            row = self.tickets.get(match.group(1))
            return SqlResult(ok=True, rows=[json.dumps(row)] if row else [])
        if script.lstrip().startswith("BEGIN;"):
            assert match is not None
            tid = match.group(1)
            row = self.tickets[tid]
            vendor = re.search(r"organiser_vendor_id = '([0-9a-f-]{36})'", script)
            if (
                row["status"] != "issued"
                or vendor is None
                or vendor.group(1) != row["organiser_vendor_id"]
            ):
                return SqlResult(ok=True, rows=[])
            row["status"] = "checked_in"
            return SqlResult(ok=True, rows=[f"{tid}|issued|checked_in|{CHECKED_IN_AT}"])
        return SqlResult(ok=True, rows=[])

    @property
    def override_audit_scripts(self) -> list[str]:
        return [s for s in self.scripts if "event_checkin_overrides" in s]


@pytest.fixture
def ticket_world() -> Generator[tuple[FakeSupabase, FakeTicketDb], None, None]:
    fake = FakeSupabase()
    fake.table("events").rows.extend(
        [
            {"id": EVENT_A, "organiser_vendor_id": VENDOR_A, "title": "Event A"},
            {"id": EVENT_A2, "organiser_vendor_id": VENDOR_A, "title": "Event A2"},
            {"id": EVENT_B, "organiser_vendor_id": VENDOR_B, "title": "Event B"},
        ]
    )
    fake.table("vendors").rows.extend(
        [
            {"id": VENDOR_A, "owner_user_id": OWNER_A},
            {"id": VENDOR_B, "owner_user_id": OWNER_B},
        ]
    )
    fake.table("event_team_members").rows.extend(
        [
            {"event_id": EVENT_A, "user_id": DOOR_USER, "role": "door", "revoked_at": None},
            {"event_id": EVENT_A, "user_id": MANAGER_USER, "role": "manager", "revoked_at": None},
        ]
    )
    db = FakeTicketDb()
    db.add(TICKET_A, vendor_id=VENDOR_A, event_id=EVENT_A, instance_id=INSTANCE_A)
    db.add(TICKET_B, vendor_id=VENDOR_B, event_id=EVENT_B, instance_id=INSTANCE_B)
    with patch(TICKETS_SQL, side_effect=db.run):
        yield fake, db


def _override_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "ticket_id": TICKET_A,
        "event_id": EVENT_A,
        "instance_id": INSTANCE_A,
        "reason": "Customer lost phone, ID verified at gate",
    }
    body.update(overrides)
    return body


def _post_override(client: TestClient, body: dict[str, Any]) -> Any:
    return client.post("/tickets/verify/override", json=body)


class TestTicketOverrideHappyPath:
    def test_owner_override_checks_in_ticket(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["ticket_id"] == TICKET_A
        assert data["from_status"] == "issued"
        assert data["to_status"] == "checked_in"
        assert data["event_id"] == EVENT_A
        assert db.tickets[TICKET_A]["status"] == "checked_in"
        assert len(db.override_audit_scripts) == 1
        assert "Customer lost phone" in db.override_audit_scripts[0]

    def test_manager_role_may_override(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=MANAGER_USER, roles=frozenset({"customer"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 200, response.text

    def test_reason_with_quote_is_sql_escaped(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(reason="O'Brien's wristband torn"))
        assert response.status_code == 200, response.text
        audit = db.override_audit_scripts[0]
        assert "O''Brien''s wristband torn" in audit
        assert "O'Brien's" not in audit

    def test_id_check_flag_uses_integer_ngwee_threshold(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        db.add(
            TICKET_A,
            vendor_id=VENDOR_A,
            event_id=EVENT_A,
            instance_id=INSTANCE_A,
            price_ngwee=ID_CHECK_THRESHOLD_NGWEE,
            id_check_enabled=True,
        )
        assert isinstance(ID_CHECK_THRESHOLD_NGWEE, int)
        assert isinstance(db.tickets[TICKET_A]["ticket_price_ngwee"], int)
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 200, response.text
        assert response.json()["id_check_required"] is True

    def test_id_check_not_required_one_ngwee_below_threshold(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        db.add(
            TICKET_A,
            vendor_id=VENDOR_A,
            event_id=EVENT_A,
            instance_id=INSTANCE_A,
            price_ngwee=ID_CHECK_THRESHOLD_NGWEE - 1,
            id_check_enabled=True,
        )
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 200, response.text
        assert response.json()["id_check_required"] is False


class TestTicketOverrideAuthz:
    def test_unauthenticated_is_401(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=None)
        response = _post_override(client, _override_body())
        assert response.status_code == 401
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_invalid_bearer_is_401(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=None)
        response = client.post(
            "/tickets/verify/override",
            json=_override_body(),
            headers={"Authorization": "Bearer test-not-a-real-token-000"},
        )
        assert response.status_code == 401

    def test_door_role_cannot_override(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=DOOR_USER, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 403
        assert db.tickets[TICKET_A]["status"] == "issued"
        assert db.override_audit_scripts == []

    def test_plain_customer_without_event_role_is_403(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=CUSTOMER_A, roles=frozenset({"customer"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 403
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_revoked_manager_is_403(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, db = ticket_world
        for row in fake.table("event_team_members").rows:
            if row["user_id"] == MANAGER_USER:
                row["revoked_at"] = "2026-11-01T00:00:00+00:00"
        client = _make_client(fake, user_id=MANAGER_USER, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 403
        assert db.tickets[TICKET_A]["status"] == "issued"


class TestTicketOverrideIdor:
    def test_other_vendor_cannot_override_event_they_do_not_own(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_B, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code in (403, 404)
        assert db.tickets[TICKET_A]["status"] == "issued"
        assert db.override_audit_scripts == []

    def test_other_vendor_cannot_override_foreign_ticket_via_own_event(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        """Vendor B passes their own event_id but vendor A's ticket id."""
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_B, roles=frozenset({"vendor"}))
        response = _post_override(
            client,
            _override_body(event_id=EVENT_B, instance_id=INSTANCE_B, ticket_id=TICKET_A),
        )
        assert response.status_code in (403, 404)
        assert db.tickets[TICKET_A]["status"] == "issued"
        assert db.override_audit_scripts == []

    def test_foreign_ticket_without_instance_id_still_denied(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_B, roles=frozenset({"vendor"}))
        response = _post_override(
            client,
            {"ticket_id": TICKET_A, "event_id": EVENT_B, "reason": "forged override attempt"},
        )
        assert response.status_code in (403, 404)
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_ticket_of_sibling_event_same_organiser_is_409_not_200(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        db.add(
            TICKET_A,
            vendor_id=VENDOR_A,
            event_id=EVENT_A2,
            instance_id=INSTANCE_A,
        )
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(instance_id=None))
        assert response.status_code == 409
        assert _error_code(response) == "ticket_wrong_event"
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_wrong_instance_is_409(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(instance_id=INSTANCE_B))
        assert response.status_code == 409
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_unknown_event_is_404(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(
            client, _override_body(event_id="e0000000-0000-0000-0000-0000000000ee")
        )
        assert response.status_code == 404

    def test_unknown_ticket_is_404(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(ticket_id=TICKET_MISSING))
        assert response.status_code == 404


class TestTicketOverrideStateAndInput:
    @pytest.mark.parametrize(
        ("status", "code"),
        [
            ("checked_in", "ticket_already_checked_in"),
            ("void", "ticket_void"),
            ("transferred", "ticket_transferred"),
        ],
    )
    def test_non_issued_ticket_is_409(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb], status: str, code: str
    ) -> None:
        fake, db = ticket_world
        db.add(
            TICKET_A, vendor_id=VENDOR_A, event_id=EVENT_A, instance_id=INSTANCE_A, status=status
        )
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 409
        assert _error_code(response) == code
        assert db.override_audit_scripts == []

    def test_cancelled_event_is_409(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, db = ticket_world
        db.add(
            TICKET_A,
            vendor_id=VENDOR_A,
            event_id=EVENT_A,
            instance_id=INSTANCE_A,
            event_status="cancelled",
        )
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 409
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_unpaid_hold_is_409(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, db = ticket_world
        db.add(
            TICKET_A,
            vendor_id=VENDOR_A,
            event_id=EVENT_A,
            instance_id=INSTANCE_A,
            order_item_id=None,
        )
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 409
        assert _error_code(response) == "ticket_unpaid_hold"
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_double_override_second_is_409(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        assert _post_override(client, _override_body()).status_code == 200
        second = _post_override(client, _override_body())
        assert second.status_code == 409
        assert len(db.override_audit_scripts) == 1

    @pytest.mark.parametrize("reason", ["", "ab", "x" * 501])
    def test_reason_length_bounds_422(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb], reason: str
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(reason=reason))
        assert response.status_code == 422
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_missing_reason_422(self, ticket_world: tuple[FakeSupabase, FakeTicketDb]) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        body = _override_body()
        del body["reason"]
        assert _post_override(client, body).status_code == 422

    def test_extra_field_rejected_422(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(vendor_id=VENDOR_B))
        assert response.status_code == 422

    def test_non_string_ids_rejected_422(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, _db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        assert _post_override(client, _override_body(ticket_id=12345)).status_code == 422

    def test_malformed_ticket_uuid_is_not_executed_as_sql(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(ticket_id="x'; DROP TABLE tickets;--"))
        assert response.status_code >= 400
        assert response.status_code != 200
        assert not any("DROP TABLE" in s for s in db.scripts)

    def test_whitespace_only_reason_rejected(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body(reason="     "))
        assert response.status_code == 422
        assert db.tickets[TICKET_A]["status"] == "issued"

    def test_padded_valid_reason_still_accepts_override(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(
            client, _override_body(reason="  Gate supervisor approved entry  ")
        )
        assert response.status_code == 200, response.text
        assert db.tickets[TICKET_A]["status"] == "checked_in"

    def test_rate_limited_is_429_and_does_not_check_in(
        self, ticket_world: tuple[FakeSupabase, FakeTicketDb]
    ) -> None:
        fake, db = ticket_world
        fake.rate_allowed = False
        client = _make_client(fake, user_id=OWNER_A, roles=frozenset({"vendor"}))
        response = _post_override(client, _override_body())
        assert response.status_code == 429
        assert db.tickets[TICKET_A]["status"] == "issued"


# --------------------------------------------------------------------------- #
# 2. GET /returns/preview
# --------------------------------------------------------------------------- #


@pytest.fixture
def returns_world() -> FakeSupabase:
    fake = FakeSupabase()
    # The preview reads (never writes) `returns` to report an open return (#1602).
    fake.table("returns")
    fake.table("orders").rows.append(
        {
            "id": ORDER_A,
            "customer_id": CUSTOMER_A,
            "vendor_id": VENDOR_A,
            "delivery_fee_ngwee": DELIVERY_NGWEE,
            "status": "delivered",
        }
    )
    fake.table("order_items").rows.append(
        {
            "id": ORDER_ITEM_A,
            "order_id": ORDER_A,
            "qty": 1,
            "unit_price_ngwee": ITEM_NGWEE,
            "title_snapshot": "Test widget",
            "is_offer_gift": False,
            "item_kind": "product",
            "offer_id": None,
        }
    )
    fake.table("order_events").rows.append(
        {
            "order_id": ORDER_A,
            "to_status": "delivered",
            "created_at": (datetime.now(tz=UTC) - timedelta(hours=1)).isoformat(),
        }
    )
    return fake


def _preview(client: TestClient, **params: Any) -> Any:
    query = {"order_item_id": ORDER_ITEM_A, "lane": 1}
    query.update(params)
    return client.get("/returns/preview", params=query)


def _call_preview(
    fake: FakeSupabase,
    *,
    user_id: str,
    roles: frozenset[str],
    order_item_id: str = ORDER_ITEM_A,
    lane: int = 1,
) -> Any:
    """Invoke the route handler directly (bypasses the query-string coercion bug)."""
    return asyncio.run(
        preview_return(
            order_item_id=order_item_id,
            lane=lane,
            current_user=CurrentUser(id=user_id, roles=roles, token="test-not-a-real-token-000"),
            service_client=_Wrapper(fake),
        )
    )


CUSTOMER_ROLES = frozenset({"customer"})


class TestReturnsPreviewHttp:
    def test_owner_lane1_preview_over_http_returns_200(self, returns_world: FakeSupabase) -> None:
        client = _make_client(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        response = _preview(client)
        assert response.status_code == 200, response.text
        assert response.json()["fee_breakdown"]["total_ngwee"] == ITEM_NGWEE + DELIVERY_NGWEE

    def test_unauthenticated_is_401(self, returns_world: FakeSupabase) -> None:
        client = _make_client(returns_world, user_id=None)
        assert _preview(client).status_code == 401

    @pytest.mark.parametrize("lane", ["0", "3", "-1", "abc", "1.5", ""])
    def test_invalid_lane_422(self, returns_world: FakeSupabase, lane: str) -> None:
        client = _make_client(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert _preview(client, lane=lane).status_code == 422

    def test_missing_params_422(self, returns_world: FakeSupabase) -> None:
        client = _make_client(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert client.get("/returns/preview", params={"lane": 1}).status_code == 422
        only_item = client.get("/returns/preview", params={"order_item_id": ORDER_ITEM_A})
        assert only_item.status_code == 422


class TestReturnsPreviewHandler:
    def test_owner_lane1_preview_integer_ngwee(self, returns_world: FakeSupabase) -> None:
        data = _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert data.lane == 1
        assert data.order_id == ORDER_A
        assert data.within_window is True
        fb = data.fee_breakdown
        assert fb["item_ngwee"] == ITEM_NGWEE
        assert fb["delivery_ngwee"] == DELIVERY_NGWEE
        assert fb["total_ngwee"] == ITEM_NGWEE + DELIVERY_NGWEE
        for key in ("item_ngwee", "delivery_ngwee", "total_ngwee"):
            assert type(fb[key]) is int
        assert fb["return_shipping_charged_to"] == "vendor"

    def test_multi_qty_total_is_exact_integer(self, returns_world: FakeSupabase) -> None:
        item = returns_world.table("order_items").rows[0]
        item["qty"] = 3
        item["unit_price_ngwee"] = 33_333
        fb = _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES).fee_breakdown
        assert fb["item_ngwee"] == 99_999
        assert fb["total_ngwee"] == 99_999 + DELIVERY_NGWEE
        assert type(fb["total_ngwee"]) is int

    def test_outside_48h_window_flagged(self, returns_world: FakeSupabase) -> None:
        returns_world.table("order_events").rows[0]["created_at"] = (
            datetime.now(tz=UTC) - timedelta(hours=49)
        ).isoformat()
        data = _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert data.within_window is False

    def test_never_delivered_not_within_window(self, returns_world: FakeSupabase) -> None:
        returns_world.table("order_events").rows.clear()
        data = _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert data.within_window is False

    def test_other_customer_cannot_preview_item_idor(self, returns_world: FakeSupabase) -> None:
        with pytest.raises(AppError) as exc_info:
            _call_preview(returns_world, user_id=CUSTOMER_B, roles=CUSTOMER_ROLES)
        assert exc_info.value.http_status in (403, 404)
        assert str(ITEM_NGWEE) not in str(exc_info.value.details)

    def test_vendor_of_the_order_cannot_preview_as_customer(
        self, returns_world: FakeSupabase
    ) -> None:
        with pytest.raises(AppError) as exc_info:
            _call_preview(returns_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        assert exc_info.value.http_status in (403, 404)

    def test_unknown_order_item_is_404(self, returns_world: FakeSupabase) -> None:
        with pytest.raises(AppError) as exc_info:
            _call_preview(
                returns_world,
                user_id=CUSTOMER_A,
                roles=CUSTOMER_ROLES,
                order_item_id="eeeeeeee-eeee-eeee-eeee-0000000000ff",
            )
        assert exc_info.value.http_status == 404

    def test_lane2_other_customer_is_ineligible_with_no_breakdown(
        self, returns_world: FakeSupabase
    ) -> None:
        data = _call_preview(returns_world, user_id=CUSTOMER_B, roles=CUSTOMER_ROLES, lane=2)
        assert data.lane2_eligible is False
        assert data.lane2_reason == "owner_mismatch"
        assert data.fee_breakdown == {}

    def test_lane2_other_customer_does_not_learn_order_id(
        self, returns_world: FakeSupabase
    ) -> None:
        try:
            data = _call_preview(returns_world, user_id=CUSTOMER_B, roles=CUSTOMER_ROLES, lane=2)
        except AppError as exc:
            assert exc.http_status in (403, 404)
            return
        assert data.order_id != ORDER_A
        assert data.within_window is False

    def test_offer_gift_item_not_previewable_409(self, returns_world: FakeSupabase) -> None:
        returns_world.table("order_items").rows[0]["is_offer_gift"] = True
        with pytest.raises(AppError) as exc_info:
            _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert exc_info.value.http_status == 409

    @pytest.mark.parametrize("lane", [1, 2])
    def test_non_owner_gets_no_gift_guard_details(
        self, returns_world: FakeSupabase, lane: int
    ) -> None:
        returns_world.table("order_items").rows[0]["is_offer_gift"] = True
        returns_world.table("order_items").rows[0]["offer_parent_item_id"] = "parent-secret"
        try:
            data = _call_preview(returns_world, user_id=CUSTOMER_B, roles=CUSTOMER_ROLES, lane=lane)
        except AppError as exc:
            assert exc.http_status == 404
            return
        assert data.order_id == ""
        assert data.lane2_reason == "owner_mismatch"
        assert "parent-secret" not in data.model_dump_json()

    def test_owner_gift_item_still_409_on_lane2_preview(self, returns_world: FakeSupabase) -> None:
        returns_world.table("order_items").rows[0]["is_offer_gift"] = True
        with pytest.raises(AppError) as exc_info:
            _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES, lane=2)
        assert exc_info.value.http_status == 409

    def test_lane2_unknown_item_same_reason_as_foreign(self, returns_world: FakeSupabase) -> None:
        data = _call_preview(
            returns_world,
            user_id=CUSTOMER_A,
            roles=CUSTOMER_ROLES,
            lane=2,
            order_item_id="eeeeeeee-eeee-eeee-eeee-0000000000ff",
        )
        assert data.lane2_reason == "owner_mismatch"
        assert data.order_id == ""

    def test_read_only_preview_does_not_mutate(self, returns_world: FakeSupabase) -> None:
        def snapshot() -> str:
            return json.dumps(
                {name: table.rows for name, table in returns_world.tables.items()}, default=str
            )

        before = snapshot()
        _call_preview(returns_world, user_id=CUSTOMER_A, roles=CUSTOMER_ROLES)
        assert before == snapshot()


# --------------------------------------------------------------------------- #
# 3. GET /vendor/payouts/statement
# --------------------------------------------------------------------------- #

PAYOUT_SQL = "app.routers.vendor_payouts.run_sql_script"


@pytest.fixture
def payout_world() -> FakeSupabase:
    fake = FakeSupabase()
    fake.table("vendors").rows.extend(
        [
            {"id": VENDOR_A, "owner_user_id": OWNER_A, "status": "active"},
            {"id": VENDOR_B, "owner_user_id": OWNER_B, "status": "active"},
        ]
    )
    return fake


def _statement_sql(vendor_id: str) -> Callable[[str], SqlResult]:
    """Return rows only when the script is scoped to ``vendor_id`` (like the real ledger)."""

    def _run(script: str) -> SqlResult:
        if f"'{vendor_id}'::uuid" not in script:
            return SqlResult(ok=True, rows=[])
        return SqlResult(
            ok=True,
            rows=[
                "2026-07-05T10:00:00+00:00|release_to_vendor|ord-1||50000",
                "2026-07-12T11:00:00+00:00|payout_executed||pay-1|-30000",
            ],
        )

    return _run


class TestVendorPayoutStatement:
    def test_vendor_gets_csv_with_integer_ngwee(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)):
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        assert (
            response.headers["content-disposition"]
            == 'attachment; filename="payout-statement-2026-07.csv"'
        )
        lines = response.text.strip().splitlines()
        assert lines[0] == "date,kind,order_id,payout_id,amount_ngwee"
        assert len(lines) == 3
        amounts = [line.split(",")[-1] for line in lines[1:]]
        assert amounts == ["50000", "-30000"]
        for amount in amounts:
            assert re.fullmatch(r"-?\d+", amount), f"non-integer ngwee amount: {amount}"
        assert sum(int(a) for a in amounts) == 20_000

    def test_empty_month_returns_header_only(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, return_value=SqlResult(ok=True, rows=[])):
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 200
        assert response.text.strip() == "date,kind,order_id,payout_id,amount_ngwee"

    def test_month_bounds_in_sql_and_december_rollover(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        seen: list[str] = []

        def _capture(script: str) -> SqlResult:
            seen.append(script)
            return SqlResult(ok=True, rows=[])

        with patch(PAYOUT_SQL, side_effect=_capture):
            assert (
                client.get("/vendor/payouts/statement", params={"month": "2026-12"}).status_code
                == 200
            )
        assert "2026-12-01T00:00:00+00:00" in seen[0]
        assert "2027-01-01T00:00:00+00:00" in seen[0]

    def test_unauthenticated_is_401(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=None)
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)) as sql:
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 401
        sql.assert_not_called()

    @pytest.mark.parametrize("roles", [frozenset({"customer"}), frozenset()])
    def test_non_vendor_role_is_403(
        self, payout_world: FakeSupabase, roles: frozenset[str]
    ) -> None:
        client = _make_client(payout_world, user_id=CUSTOMER_A, roles=roles)
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)) as sql:
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 403
        sql.assert_not_called()

    def test_vendor_role_without_vendor_profile_is_403(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=CUSTOMER_B, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)) as sql:
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 403
        sql.assert_not_called()

    def test_vendor_b_never_receives_vendor_a_rows(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=OWNER_B, roles=frozenset({"vendor"}))
        scripts: list[str] = []
        scoped = _statement_sql(VENDOR_A)

        def _capture(script: str) -> SqlResult:
            scripts.append(script)
            return scoped(script)

        with patch(PAYOUT_SQL, side_effect=_capture):
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 200
        assert response.text.strip() == "date,kind,order_id,payout_id,amount_ngwee"
        assert scripts and all(VENDOR_A not in s for s in scripts)
        assert all(VENDOR_B in s for s in scripts)

    def test_vendor_id_query_param_cannot_override_owner_scope(
        self, payout_world: FakeSupabase
    ) -> None:
        client = _make_client(payout_world, user_id=OWNER_B, roles=frozenset({"vendor"}))
        scripts: list[str] = []

        def _capture(script: str) -> SqlResult:
            scripts.append(script)
            return SqlResult(ok=True, rows=[])

        with patch(PAYOUT_SQL, side_effect=_capture):
            response = client.get(
                "/vendor/payouts/statement",
                params={"month": "2026-07", "vendor_id": VENDOR_A},
            )
        assert response.status_code == 200
        assert scripts and all(VENDOR_A not in s for s in scripts)

    @pytest.mark.parametrize(
        "month", ["2026-7", "202607", "2026/07", "abcd-ef", "26-07", "2026-07-01", "", "2026-0a"]
    )
    def test_malformed_month_422(self, payout_world: FakeSupabase, month: str) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)) as sql:
            response = client.get("/vendor/payouts/statement", params={"month": month})
        assert response.status_code == 422
        sql.assert_not_called()

    @pytest.mark.parametrize("month", ["2026-13", "2026-00", "2026-99"])
    def test_out_of_range_month_400(self, payout_world: FakeSupabase, month: str) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)) as sql:
            response = client.get("/vendor/payouts/statement", params={"month": month})
        assert response.status_code == 400
        assert _error_code(response) == "invalid_month"
        sql.assert_not_called()

    def test_missing_month_422(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        assert client.get("/vendor/payouts/statement").status_code == 422

    def test_ledger_failure_is_500_without_leaking_csv(self, payout_world: FakeSupabase) -> None:
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, return_value=SqlResult(ok=False, rows=[], error="boom")):
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 500
        assert "amount_ngwee" not in response.text

    def test_rate_limited_is_429(self, payout_world: FakeSupabase) -> None:
        payout_world.rate_allowed = False
        client = _make_client(payout_world, user_id=OWNER_A, roles=frozenset({"vendor"}))
        with patch(PAYOUT_SQL, side_effect=_statement_sql(VENDOR_A)) as sql:
            response = client.get("/vendor/payouts/statement", params={"month": "2026-07"})
        assert response.status_code == 429
        sql.assert_not_called()
