"""More ownership tests for list routes with no id in the path (follow-up to
``test_list_routes_scoped_to_caller.py``).

Covers the points history, the ticket wallet, inbound ticket transfers, and the RFQ and
enquiry thread lists. Another customer's rows sit beside the caller's in the fake database;
the caller must get only their own back. A control test as the owner proves each route
serves data, so the refusals are not passing on an error. Removing the caller filter from a
handler makes that route's stranger test fail.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, RecordingQuery, make_app

OWNER = "11111111-1111-1111-1111-111111111111"
STRANGER = "22222222-2222-2222-2222-222222222222"
VENDOR = "33333333-3333-3333-3333-333333333333"
OWNER_PHONE = "+260971110001"
STRANGER_PHONE = "+260971110002"
FRIEND_OF_OWNER = "44444444-4444-4444-4444-444444444444"
FRIEND_OF_STRANGER = "55555555-5555-5555-5555-555555555555"
STAMP = "2026-12-01T10:00:00Z"


def _ticket(ticket_id: str, holder: str, name: str) -> dict[str, Any]:
    return {
        "id": ticket_id,
        "holder_user_id": holder,
        "holder_name": name,
        "status": "issued",
        "instance_id": "inst-1",
        "ticket_type_id": "type-1",
        "order_item_id": f"item-{ticket_id}",
        "created_at": STAMP,
    }


def _rfq(thread_id: str, customer: str, details: str) -> dict[str, Any]:
    return {
        "id": thread_id,
        "customer_id": customer,
        "vendor_id": VENDOR,
        "listing_id": None,
        "service_id": None,
        "requested_details": details,
        "status": "open",
        "created_at": STAMP,
        "last_message_at": STAMP,
    }


def _enquiry(thread_id: str, customer: str) -> dict[str, Any]:
    return {
        "id": thread_id,
        "subject_kind": "listing",
        "subject_id": "listing-1",
        "vendor_id": VENDOR,
        "customer_id": customer,
        "status": "open",
        "last_message_at": STAMP,
        "created_at": STAMP,
    }


def _transfer(transfer_id: str, to_phone: str, ticket_id: str) -> dict[str, Any]:
    return {
        "id": transfer_id,
        "ticket_id": ticket_id,
        "to_phone": to_phone,
        "status": "pending",
        "expires_at": "2099-01-01T00:00:00Z",
        "created_at": STAMP,
    }


class _OrQuery(RecordingQuery):
    """Models ``.or_("a.eq.X,b.eq.X")``, which the base fake ignores."""

    def or_(self, expression: str, *_a: Any, **_k: Any) -> RecordingQuery:
        clauses = [tuple(part.split(".eq.", 1)) for part in expression.split(",")]
        self._filters.append(("any_eq", "", clauses))
        return self


class _ProjectingClient(RecordingClient):
    """Base fake plus ``.or_`` filtering, and ``user_id`` dropped from points rows.

    The real points query does not select ``user_id``, and the strict response model rejects
    extra columns, so the filter column must not reach the handler.
    """

    def table(self, name: str) -> RecordingQuery:
        return _OrQuery(self, name)

    def select_rows(self, table: str, filters: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
        plain = [f for f in filters if f[0] != "any_eq"]
        rows = super().select_rows(table, plain)
        for op, _column, clauses in filters:
            if op == "any_eq":
                rows = [r for r in rows if any(str(r.get(c)) == v for c, v in clauses)]
        if table != "points_ledger":
            return rows
        return [{k: v for k, v in row.items() if k != "user_id"} for row in rows]


def _unseen(row_id: str, recipient: str) -> dict[str, Any]:
    return {"id": row_id, "recipient_user_id": recipient, "audience": "customer", "seen_at": None}


def _seed() -> RecordingClient:
    return _ProjectingClient(
        {
            "points_ledger": [
                {
                    "id": "pl-own",
                    "user_id": OWNER,
                    "points": 11,
                    "reason": "review",
                    "created_at": STAMP,
                },
                {
                    "id": "pl-str",
                    "user_id": STRANGER,
                    "points": 77,
                    "reason": "review",
                    "created_at": STAMP,
                },
            ],
            "tickets": [
                _ticket("t-own", OWNER, "Owner Holder"),
                _ticket("t-str", STRANGER, "Stranger Holder"),
            ],
            "event_instances": [{"id": "inst-1", "starts_at": STAMP, "event_id": "ev-1"}],
            "events": [{"id": "ev-1", "title": "Big Show", "venue": "Hall", "slug": "big-show"}],
            "ticket_types": [{"id": "type-1", "name": "General", "kind": "paid"}],
            "profiles": [
                {"id": OWNER, "phone": OWNER_PHONE},
                {"id": STRANGER, "phone": STRANGER_PHONE},
                {"id": FRIEND_OF_OWNER, "display_name": "Owner Friend"},
                {"id": FRIEND_OF_STRANGER, "display_name": "Stranger Friend"},
            ],
            "ticket_transfers": [
                _transfer("tr-own", OWNER_PHONE, "t-own"),
                _transfer("tr-str", STRANGER_PHONE, "t-str"),
            ],
            "rfq_threads": [
                _rfq("rfq-own", OWNER, "owner needs a quote"),
                _rfq("rfq-str", STRANGER, "stranger needs a quote"),
            ],
            "enquiry_threads": [_enquiry("enq-own", OWNER), _enquiry("enq-str", STRANGER)],
            "contacts": [
                {"user_a": OWNER, "user_b": FRIEND_OF_OWNER, "created_at": STAMP},
                {"user_a": FRIEND_OF_STRANGER, "user_b": STRANGER, "created_at": STAMP},
            ],
            "chat_threads": [
                {
                    "id": "chat-own",
                    "user_a": OWNER,
                    "user_b": FRIEND_OF_OWNER,
                    "last_message_at": STAMP,
                },
                {
                    "id": "chat-str",
                    "user_a": FRIEND_OF_STRANGER,
                    "user_b": STRANGER,
                    "last_message_at": STAMP,
                },
            ],
            "in_app_notifications": [
                _unseen("un-1", OWNER),
                _unseen("un-2", STRANGER),
                _unseen("un-3", STRANGER),
                _unseen("un-4", STRANGER),
            ],
        }
    )


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Any:
    def build(user: str) -> TestClient:
        fake = _seed()
        app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
        monkeypatch.setattr("app.routers.points.points_enabled", lambda *_a, **_k: True)
        monkeypatch.setattr("app.services.social.flag.social_contacts_enabled", lambda *_a: True)
        monkeypatch.setattr("app.routers.ticket_transfer.ticket_sending_live", lambda *_a: True)
        # Inbound transfers match on the phone Supabase Auth has confirmed, which this fake
        # has no API for: answer it with the caller's own number. (raising=False keeps this
        # valid before the router imports the lookup.)
        phones = {OWNER: OWNER_PHONE, STRANGER: STRANGER_PHONE}
        monkeypatch.setattr(
            "app.routers.ticket_transfer.lookup_confirmed_phone_strict",
            lambda _client, *, user_id: phones.get(user_id),
            raising=False,
        )
        return TestClient(app, raise_server_exceptions=False)

    return build


# (path, text only the owner's row has, text only the stranger's row has)
LISTS = [
    ("/me/points", "pl-own", "pl-str"),
    ("/account/tickets", "Owner Holder", "Stranger Holder"),
    ("/tickets/transfers/inbound", "tr-own", "tr-str"),
    ("/rfq", "owner needs a quote", "stranger needs a quote"),
    ("/enquiries", "enq-own", "enq-str"),
    ("/contacts", "Owner Friend", "Stranger Friend"),
    ("/chats", "chat-own", "chat-str"),
]
_IDS = [path for path, _own, _other in LISTS]


@pytest.mark.parametrize(("path", "owner_text", "stranger_text"), LISTS, ids=_IDS)
def test_owner_gets_only_their_rows(
    harness: Any, path: str, owner_text: str, stranger_text: str
) -> None:
    """Control: the list serves data, so the stranger test below cannot pass on an error."""
    with harness(OWNER) as client:
        response = client.get(path, headers=AUTH)
    assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"
    assert owner_text in response.text, f"{path}: the owner's own row is missing"
    assert stranger_text not in response.text


@pytest.mark.parametrize(("path", "owner_text", "stranger_text"), LISTS, ids=_IDS)
def test_list_hides_other_customers_rows(
    harness: Any, path: str, owner_text: str, stranger_text: str
) -> None:
    with harness(STRANGER) as client:
        response = client.get(path, headers=AUTH)
    assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"
    assert stranger_text in response.text, f"{path}: the caller's own row is missing"
    assert owner_text not in response.text, f"{path} returned a row of another customer"


@pytest.mark.parametrize(("user", "expected"), [(OWNER, 1), (STRANGER, 3)])
def test_unseen_notification_count_counts_only_the_callers_rows(
    harness: Any, user: str, expected: int
) -> None:
    """The fake counts the rows left after the filters, so an unscoped query would give 4."""
    with harness(user) as client:
        response = client.get("/me/notifications/unseen-count", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json() == {"unseen": expected}


def test_contact_list_has_exactly_the_callers_contacts(harness: Any) -> None:
    """Names alone can hide a leak (an unscoped list names the wrong person), so count ids."""
    with harness(STRANGER) as client:
        response = client.get("/contacts", headers=AUTH)
    assert response.status_code == 200, response.text
    assert [item["user_id"] for item in response.json()["items"]] == [FRIEND_OF_STRANGER]
