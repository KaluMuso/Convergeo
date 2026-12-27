"""Every event waits for a full admin before it goes live."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.routers import organiser_events
from app.services.events import approval, high_value
from app.services.events.approval import approval_required
from fastapi.testclient import TestClient
from tests.helpers.memory_db import MemoryDb

OWNER = "00000000-0000-0000-0000-00000000000a"
ADMIN = "00000000-0000-0000-0000-00000000000b"
SHOP = "50000000-0000-0000-0000-000000000001"
EVENT = "e0000000-0000-0000-0000-000000000001"
DATE = "d0000000-0000-0000-0000-000000000001"
TYPE = "70000000-0000-0000-0000-000000000001"
SOON = datetime.now(UTC).replace(microsecond=0) + timedelta(days=20)


class Harness:
    def __init__(self, client: TestClient, db: MemoryDb) -> None:
        self.client, self.db = client, db
        self.user = CurrentUser(id=OWNER, roles=frozenset({"vendor"}), token="t")

    def act_as(self, *roles: str) -> None:
        user_id = OWNER if roles == ("vendor",) else ADMIN
        self.user = CurrentUser(id=user_id, roles=frozenset(roles), token="t")

    def call(self, method: str, path: str, body: Any = None) -> Any:
        return self.client.request(method, path, json=body, headers={"Authorization": "Bearer t"})

    def publish(self) -> Any:
        self.act_as("vendor")
        return self.call("POST", f"/organiser/events/{EVENT}/publish")

    def queue(self) -> list[dict[str, Any]]:
        self.act_as("admin")
        response = self.call("GET", "/admin/event-approvals")
        assert response.status_code == 200, response.text
        items: list[dict[str, Any]] = response.json()["items"]
        return items

    def approve(self, version: str | None = None) -> Any:
        version = version or self.queue()[0]["version"]
        self.act_as("admin")
        return self.call("POST", f"/admin/event-approvals/{EVENT}/approve", {"version": version})

    @property
    def status(self) -> str:
        return str(self.db["events"][0]["status"])

    def go_live(self) -> None:
        self.publish()
        assert self.approve().status_code == 200
        assert self.status == "published"


@pytest.fixture
def h(monkeypatch: pytest.MonkeyPatch) -> Generator[Harness, None, None]:
    db = MemoryDb()
    db["feature_flags"].append({"flag": "event_approval_required", "enabled": True})
    db["vendors"].append(
        {"id": SHOP, "owner_user_id": OWNER, "status": "active", "display_name": "Zed Nights"}
    )
    db["events"].append(
        {
            "id": EVENT,
            "organiser_vendor_id": SHOP,
            "title": "Jazz night",
            "slug": "jazz-night",
            "status": "draft",
            "visibility": "public",
            "event_type": "standard",
            "venue": "Showgrounds",
            "images": [],
        }
    )
    db["event_instances"].append(
        {"id": DATE, "event_id": EVENT, "starts_at": SOON.isoformat(), "capacity": 50}
    )
    db["ticket_types"].append(
        {
            "id": TYPE,
            "event_id": EVENT,
            "kind": "fixed",
            "name": "Entry",
            "price_ngwee": 5000,
            "attendee_named": False,
            "pass_kind": "single",
        }
    )
    monkeypatch.setattr(organiser_events, "scope_owner_vendor_query", lambda query: query)
    monkeypatch.setattr("app.routers.ticket_types.scope_owner_vendor_query", lambda query: query)
    monkeypatch.setattr(organiser_events, "_require_active_kyc_vendor", lambda *_: None)
    monkeypatch.setattr(high_value, "count_upheld_event_disputes", lambda _vendor: 0)
    monkeypatch.setattr(high_value, "assert_high_value_publish_allowed", lambda _event: None)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: db)
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: db)
    app = create_app()
    harness: list[Harness] = []
    app.dependency_overrides[get_current_user] = lambda: harness[0].user
    app.dependency_overrides[get_supabase_client] = lambda: db
    with TestClient(app, raise_server_exceptions=False) as client:
        harness.append(Harness(client, db))
        yield harness[0]


def test_publishing_only_asks_for_approval(h: Harness) -> None:
    response = h.publish()
    assert response.status_code == 200, response.text
    event = response.json()["event"]
    assert (event["status"], event["approval"]) == ("draft", "pending")
    assert h.status == "draft"

    (item,) = h.queue()
    assert item["organiser_name"] == "Zed Nights"
    assert item["ticket_types"][0]["price_ngwee"] == 5000
    assert item["was_live"] is False


def test_asking_twice_keeps_the_place_in_the_queue(h: Harness) -> None:
    h.publish()
    first = h.db["event_approvals"][0]["submitted_at"]
    assert h.publish().status_code == 200
    assert [row["submitted_at"] for row in h.db["event_approvals"]] == [first]


def test_approval_puts_it_live_and_is_written_down(h: Harness) -> None:
    h.publish()
    assert h.approve().status_code == 200
    assert h.status == "published"
    assert h.db["event_approvals"][0]["decided_by"] == ADMIN
    assert [row["action"] for row in h.db["audit_log"]] == ["admin.events.approve"]
    assert h.queue() == []


def test_sent_back_with_a_reason_then_asked_again(h: Harness) -> None:
    h.publish()
    version = h.queue()[0]["version"]
    path = f"/admin/event-approvals/{EVENT}/send-back"
    assert h.call("POST", path, {"version": version}).status_code == 422
    assert h.call("POST", path, {"version": version, "reason": "   "}).status_code == 422
    body = {"version": version, "reason": "Add the full address"}
    assert h.call("POST", path, body).status_code == 200
    assert h.queue() == []

    h.act_as("vendor")
    event = h.call("GET", f"/organiser/events/{EVENT}").json()["event"]
    assert event["approval"] == "changes_requested"
    assert event["approval_reason"] == "Add the full address"
    listed = h.call("GET", "/organiser/events").json()["items"][0]
    assert listed["approval"] == "changes_requested"

    assert h.publish().json()["event"]["approval"] == "pending"
    assert len(h.queue()) == 1


@pytest.mark.parametrize("roles", [("vendor",), ("moderator",), ("rbac_events",)])
def test_only_a_full_admin_decides(h: Harness, roles: tuple[str, ...]) -> None:
    h.db["admin_roles"].append({"key": "rbac_events", "permissions": ["events.manage"]})
    h.publish()
    version = h.queue()[0]["version"]
    h.act_as(*roles)
    base = f"/admin/event-approvals/{EVENT}"
    assert h.call("GET", "/admin/event-approvals").status_code == 403
    assert h.call("POST", f"{base}/approve", {"version": version}).status_code == 403
    sent_back = h.call("POST", f"{base}/send-back", {"version": version, "reason": "No"})
    assert sent_back.status_code == 403
    assert h.status == "draft"


def test_approves_only_what_was_on_screen(h: Harness) -> None:
    h.publish()
    version = h.queue()[0]["version"]
    h.db["events"][0]["title"] = "Something else"
    response = h.approve(version)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "event_changed_since_review"
    assert h.status == "draft"


def test_an_event_nobody_submitted_cannot_be_approved(h: Harness) -> None:
    h.publish()
    version = h.queue()[0]["version"]
    h.db["event_approvals"].clear()
    assert h.approve(version).status_code == 409
    assert h.status == "draft"


def test_an_edit_landing_during_approval_is_caught(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h.publish()
    version = h.queue()[0]["version"]

    def edit_meanwhile(*_: Any) -> None:
        h.db["ticket_types"][0]["price_ngwee"] = 9000

    monkeypatch.setattr(
        "app.routers.admin_event_approvals.assert_event_ready_to_publish", edit_meanwhile
    )
    assert h.approve(version).status_code == 409
    assert h.status == "draft"
    assert h.queue()[0]["ticket_types"][0]["price_ngwee"] == 9000


def test_publish_checks_run_again_on_approval(h: Harness) -> None:
    h.publish()
    h.db["event_instances"][0]["starts_at"] = (SOON - timedelta(days=60)).isoformat()
    response = h.approve()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "past_instance"
    assert (h.status, h.db["event_approvals"][0]["state"]) == ("draft", "pending")


EVENT_PATH = f"/organiser/events/{EVENT}"
LATER = [{"id": DATE, "starts_at": (SOON + timedelta(days=1)).isoformat(), "capacity": 50}]
BIGGER = [{"id": DATE, "starts_at": SOON.isoformat(), "capacity": 80}]
NEW_TYPE = {"kind": "tier", "name": "VIP", "price_ngwee": 20000}
EARLY = {"early_bird_price_ngwee": 100, "early_bird_until": (SOON - timedelta(days=5)).isoformat()}


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("PATCH", EVENT_PATH, {"venue": "Somewhere else"}),
        ("PATCH", EVENT_PATH, {"city": "Ndola"}),
        ("PATCH", EVENT_PATH, {"instances": LATER}),
        ("PATCH", f"/organiser/ticket-types/{TYPE}", {"price_ngwee": 6000}),
        ("PUT", f"/organiser/ticket-types/{TYPE}/early-bird", EARLY),
        (
            "PUT",
            f"/organiser/ticket-types/{TYPE}/price-tiers",
            {"tiers": [{"min_qty": 5, "price_ngwee": 4000}]},
        ),
        ("DELETE", f"/organiser/ticket-types/{TYPE}", None),
    ],
)
def test_date_place_or_price_needs_approval_again(
    h: Harness, method: str, path: str, body: Any
) -> None:
    h.go_live()
    h.act_as("vendor")
    response = h.call(method, path, body)
    assert response.status_code in (200, 204), response.text
    assert h.status == "draft"
    if path == EVENT_PATH:
        event = response.json()["event"]
        assert (event["status"], event["approval"]) == ("draft", "pending")
    assert [item["was_live"] for item in h.queue()] == [True]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (EVENT_PATH, {"title": "Jazz evening", "description": "Doors at six"}),
        (EVENT_PATH, {"venue": "Showgrounds", "instances": BIGGER}),
        (f"/organiser/ticket-types/{TYPE}", {"name": "Standard", "price_ngwee": 5000}),
    ],
)
def test_other_changes_stay_live(h: Harness, path: str, body: Any) -> None:
    h.go_live()
    h.act_as("vendor")
    response = h.call("PATCH", path, body)
    assert response.status_code == 200, response.text
    assert h.status == "published"
    assert h.queue() == []


def test_a_running_series_can_be_approved_again(h: Harness) -> None:
    h.go_live()
    gone = (SOON - timedelta(days=40)).isoformat()
    h.db["event_instances"].append(
        {"id": "past", "event_id": EVENT, "starts_at": gone, "ends_at": gone, "capacity": 50}
    )
    h.act_as("vendor")
    assert h.call("PATCH", EVENT_PATH, {"venue": "Somewhere else"}).status_code == 200
    assert h.approve().status_code == 200
    assert h.status == "published"


def _send_back(h: Harness) -> None:
    body = {"version": h.queue()[0]["version"], "reason": "Which gate?"}
    path = f"/admin/event-approvals/{EVENT}/send-back"
    assert h.call("POST", path, body).status_code == 200


def test_a_running_series_can_be_sent_back_and_asked_again(h: Harness) -> None:
    h.go_live()
    gone = (SOON - timedelta(days=40)).isoformat()
    h.db["event_instances"].append(
        {"id": "past", "event_id": EVENT, "starts_at": gone, "ends_at": gone, "capacity": 50}
    )
    h.act_as("vendor")
    assert h.call("PATCH", EVENT_PATH, {"venue": "Somewhere else"}).status_code == 200
    _send_back(h)
    response = h.publish()
    assert response.status_code == 200, response.text
    assert response.json()["event"]["was_live"] is True
    assert h.queue()[0]["was_live"] is True
    assert h.approve().status_code == 200


@pytest.mark.parametrize("sent_back", [False, True])
def test_an_event_that_took_place_while_held_can_be_ended(h: Harness, sent_back: bool) -> None:
    h.go_live()
    h.act_as("vendor")
    h.call("PATCH", EVENT_PATH, {"venue": "Somewhere else"})
    if sent_back:
        _send_back(h)
    h.db["event_instances"][0]["starts_at"] = (SOON - timedelta(days=60)).isoformat()
    if not sent_back:
        assert h.approve().json()["error"]["code"] == "event_dates_over"
    assert h.publish().json()["error"]["code"] == "event_dates_over"
    response = h.call("POST", f"{EVENT_PATH}/end")
    assert response.status_code == 200, response.text
    assert h.status == "completed"
    assert h.queue() == []


def test_a_new_draft_cannot_be_ended(h: Harness) -> None:
    h.publish()
    assert h.call("POST", f"{EVENT_PATH}/end").status_code == 422
    assert h.status == "draft"


def test_a_price_that_cannot_be_checked_again_is_not_left_on_sale(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h.go_live()
    real, reads = approval.load_event_content, []

    def flaky(client: Any, event_id: str) -> Any:
        reads.append(event_id)
        if len(reads) > 1:
            raise RuntimeError("lost the database")
        return real(client, event_id)

    monkeypatch.setattr(approval, "load_event_content", flaky)
    h.act_as("vendor")
    path = f"/organiser/ticket-types/{TYPE}"
    assert h.call("PATCH", path, {"price_ngwee": 6000}).status_code == 500
    assert h.status == "draft"
    assert [item["was_live"] for item in h.queue()] == [True]


def test_going_back_survives_a_dropped_connection(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h.go_live()
    real, tries = approval.submit_for_approval, []

    def flaky(*args: Any, **kwargs: Any) -> None:
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("dropped")
        real(*args, **kwargs)

    monkeypatch.setattr(approval, "submit_for_approval", flaky)
    h.act_as("vendor")
    assert h.call("PATCH", EVENT_PATH, {"venue": "Somewhere else"}).status_code == 200
    assert (h.status, len(h.queue())) == ("draft", 1)


def test_cancelled_while_being_approved_is_not_reported_live(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h.publish()
    version = h.queue()[0]["version"]

    def cancel_meanwhile(*_: Any) -> None:
        h.db["events"][0]["status"] = "cancelled"

    monkeypatch.setattr(
        "app.routers.admin_event_approvals.assert_event_ready_to_publish", cancel_meanwhile
    )
    assert h.approve(version).status_code == 409
    assert h.status == "cancelled"
    assert not [r for r in h.db["audit_log"] if r.get("action") == "admin.events.approve"]


def test_organiser_pages_open_when_approvals_cannot_be_read(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> None:
        raise RuntimeError("no such table")

    monkeypatch.setattr(approval, "load_approvals", broken)
    assert h.call("GET", "/organiser/events").status_code == 200
    assert h.call("GET", EVENT_PATH).status_code == 200


def test_change_that_fails_half_way_still_goes_back(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    h.go_live()

    def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("lost the database")

    monkeypatch.setattr(organiser_events, "_sync_instances", broken)
    h.act_as("vendor")
    body = {"venue": "Somewhere else", "instances": LATER}
    assert h.call("PATCH", EVENT_PATH, body).status_code == 500
    assert h.status == "draft"


def test_switched_off_organisers_publish_by_themselves(h: Harness) -> None:
    h.db["feature_flags"][0]["enabled"] = False
    assert h.publish().json()["event"]["status"] == "published"
    h.act_as("vendor")
    h.call("PATCH", EVENT_PATH, {"venue": "Somewhere else"})
    assert h.status == "published"
    assert h.db["event_approvals"] == []


def test_only_an_explicit_off_skips_approval(monkeypatch: pytest.MonkeyPatch) -> None:
    db = MemoryDb()
    assert approval_required(db)
    db["feature_flags"].append({"flag": approval.APPROVAL_REQUIRED_FLAG, "enabled": None})
    assert approval_required(db)
    monkeypatch.setattr(db, "table", lambda _name: 1 / 0)
    assert approval_required(db)
