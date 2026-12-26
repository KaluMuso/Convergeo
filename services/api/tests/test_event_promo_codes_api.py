"""Promo and tracking codes on the organiser's event page."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.routers import organiser_event_ops
from postgrest.exceptions import APIError
from tests.helpers.memory_db import MemoryQuery
from tests.test_event_approval import EVENT, Harness
from tests.test_event_approval import h as h

BASE = f"/organiser/events/{EVENT}"
CODE = {"code": "save10", "discount_kind": "percent", "discount_value": 10}


@pytest.fixture(autouse=True)
def _own_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(organiser_event_ops, "scope_owner_vendor_query", lambda query: query)


def _reason(response: Any) -> str:
    return str(response.json()["error"]["details"]["message_key"]).rsplit(".", 1)[-1]


@pytest.mark.parametrize("path", ["promos", "affiliates"])
def test_a_repeated_code_is_explained(
    h: Harness, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    real = MemoryQuery.execute

    def execute(self: MemoryQuery) -> Any:
        if self._op == "insert":
            raise APIError({"code": "23505", "message": "duplicate"})
        return real(self)

    monkeypatch.setattr(MemoryQuery, "execute", execute)
    response = h.call("POST", f"{BASE}/{path}", CODE if path == "promos" else {"code": "abc"})
    assert (response.status_code, _reason(response)) == (409, "codeTaken")


def test_dates_must_make_sense(h: Harness) -> None:
    now = datetime.now(UTC)
    later, latest = (now + timedelta(days=n) for n in (2, 3))
    for dates in (
        {"ends_at": "next week"},
        {"ends_at": (now - timedelta(days=1)).isoformat()},
        {"starts_at": latest.isoformat(), "ends_at": later.isoformat()},
    ):
        response = h.call("POST", f"{BASE}/promos", CODE | dates)
        assert (response.status_code, _reason(response)) == (422, "promoDatesInvalid")
    good = {"starts_at": later.isoformat(), "ends_at": latest.isoformat().replace("+00:00", "Z")}
    assert h.call("POST", f"{BASE}/promos", CODE | good).status_code == 200


def test_a_code_can_be_stopped_by_its_own_organiser_only(h: Harness) -> None:
    promo = h.call("POST", f"{BASE}/promos", CODE).json()
    stop = f"promos/{promo['id']}/stop"

    other = dict(h.db["events"][0], id="e0000000-0000-0000-0000-000000000002")
    h.db["events"].append(other)
    assert h.call("POST", f"/organiser/events/{other['id']}/{stop}").status_code == 404
    assert h.db["event_promo_codes"][0]["active"] is True

    h.db["events"][0]["organiser_vendor_id"] = "50000000-0000-0000-0000-000000000009"
    assert h.call("POST", f"{BASE}/{stop}").status_code == 404
    assert h.db["event_promo_codes"][0]["active"] is True

    h.db["events"][0]["organiser_vendor_id"] = other["organiser_vendor_id"]
    response = h.call("POST", f"{BASE}/{stop}")
    assert (response.status_code, response.json()["active"]) == (200, False)
