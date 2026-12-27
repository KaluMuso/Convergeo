"""What an organiser may change on a ticket type once people have booked it."""

from __future__ import annotations

from typing import Any

import pytest
from postgrest.exceptions import APIError
from tests.helpers.memory_db import MemoryQuery
from tests.test_event_approval import DATE, EVENT, TYPE, Harness
from tests.test_event_approval import h as h

PATH = f"/organiser/ticket-types/{TYPE}"


def _refused(response: Any) -> str:
    assert response.status_code in (409, 422), response.text
    details = response.json()["error"]["details"]
    return str(details["message_key"]).removeprefix("vendor.")


def _book(h: Harness, date: str, count: int, status: str = "issued") -> None:
    h.db["tickets"].extend(
        {
            "id": f"{date}-{n}-{status}",
            "ticket_type_id": TYPE,
            "instance_id": date,
            "status": status,
        }
        for n in range(count)
    )


@pytest.mark.parametrize("field", ["kind", "name", "price_ngwee", "attendee_named", "pass_kind"])
def test_a_required_value_cannot_be_cleared(h: Harness, field: str) -> None:
    before = dict(h.db["ticket_types"][0])
    assert h.call("PATCH", PATH, {field: None}).status_code == 422
    assert h.db["ticket_types"][0] == before


def test_limits_and_perks_can_be_cleared(h: Harness) -> None:
    h.db["ticket_types"][0].update(qty_cap=10, per_customer_cap=2, perks="Drink")
    response = h.call("PATCH", PATH, {"qty_cap": None, "per_customer_cap": None, "perks": None})
    assert response.status_code == 200, response.text
    assert (response.json()["qty_cap"], response.json()["perks"]) == (None, None)


def test_the_limit_counts_the_fullest_date_not_all_dates(h: Harness) -> None:
    _book(h, DATE, 3)
    _book(h, "another-date", 4)
    _book(h, DATE, 9, status="void")
    assert _refused(h.call("PATCH", PATH, {"qty_cap": 3})) == "tickets.errors.capBelowSold"
    assert h.call("PATCH", PATH, {"qty_cap": 4}).status_code == 200


def test_the_price_stays_above_its_discounts(h: Harness) -> None:
    h.db["ticket_types"][0].update(early_bird_price_ngwee=3000)
    h.db["ticket_type_price_tiers"].append(
        {"ticket_type_id": TYPE, "min_qty": 5, "price_ngwee": 4000}
    )
    assert _refused(h.call("PATCH", PATH, {"price_ngwee": 4000})) == "tickets.errors.belowDiscount"
    free = {"kind": "free_rsvp", "price_ngwee": 0}
    assert _refused(h.call("PATCH", PATH, free)) == "tickets.errors.belowDiscount"
    assert h.call("PATCH", PATH, {"price_ngwee": 4001}).status_code == 200


@pytest.mark.parametrize("status", ["cancelled", "completed"])
@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        (
            "POST",
            f"/organiser/events/{EVENT}/ticket-types",
            {"kind": "tier", "name": "VIP", "price_ngwee": 9000},
        ),
        ("PATCH", PATH, {"price_ngwee": 6000}),
        ("DELETE", PATH, None),
        ("PUT", f"{PATH}/allocations", {"allocations": []}),
        ("PUT", f"{PATH}/early-bird", {}),
        ("PUT", f"{PATH}/price-tiers", {"tiers": []}),
    ],
)
def test_a_finished_event_keeps_its_tickets(
    h: Harness, status: str, method: str, path: str, body: Any
) -> None:
    h.db["events"][0]["status"] = status
    before = [dict(row) for row in h.db["ticket_types"]]
    assert _refused(h.call(method, path, body)) == "events.errors.not_editable"
    assert h.db["ticket_types"] == before


def test_deleting_says_who_still_needs_the_type(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    _book(h, DATE, 1)
    assert _refused(h.call("DELETE", PATH)) == "tickets.errors.hasSales"

    # Only a cancelled ticket is left: the database still refuses the delete.
    h.db["tickets"][0]["status"] = "void"
    real = MemoryQuery.execute

    def execute(self: MemoryQuery) -> Any:
        if self._op == "delete":
            raise APIError({"code": "23503", "message": "still referenced"})
        return real(self)

    monkeypatch.setattr(MemoryQuery, "execute", execute)
    assert _refused(h.call("DELETE", PATH)) == "tickets.errors.hasHistory"
