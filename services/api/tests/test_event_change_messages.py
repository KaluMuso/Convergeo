"""Guests hear about a new date or place, and only about that."""

from __future__ import annotations

import pytest
from tests.test_event_approval import BIGGER, DATE, EVENT_PATH, LATER, TYPE, Harness
from tests.test_event_approval import h as h

GUEST = "60000000-0000-0000-0000-000000000001"


@pytest.mark.parametrize(("dates", "told"), [(BIGGER, 0), (LATER, 1)])
def test_more_places_is_not_a_new_date(
    h: Harness, dates: list[dict[str, object]], told: int
) -> None:
    h.go_live()
    h.act_as("vendor")
    h.db["tickets"].append(
        {
            "id": "70000000-0000-0000-0000-000000000001",
            "instance_id": DATE,
            "ticket_type_id": TYPE,
            "holder_user_id": GUEST,
            "status": "issued",
        }
    )
    before = len(h.db["notification_outbox"])
    assert h.call("PATCH", EVENT_PATH, {"instances": dates}).status_code == 200
    assert len(h.db["notification_outbox"]) - before == told
    assert len(h.db["event_reschedules"]) == told
