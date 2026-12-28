"""The saved-search tick reads matches in pages and never skips one it has not read."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.routers import internal_retention
from app.routers.internal_retention import TickResult, run_saved_search_alerts
from tests.test_home_feed import FakeClient, FakeQuery, FakeTable
from tests.test_retention_and_recommendations import CUSTOMER_ID, NOW


class _LimitQuery(FakeQuery):
    """The shared fake ignores ``limit`` and JSON paths; both are needed here."""

    count: int | None = None

    def limit(self, count: int) -> FakeQuery:
        self.count = count
        return self

    def execute(self) -> MagicMock:
        if self.op == "insert" and "dedupe_key" in self.payload:
            key = self.payload["dedupe_key"]
            if any(row.get("dedupe_key") == key for row in self.table.rows):
                return MagicMock(data=[])  # UNIQUE(dedupe_key)
        response = super().execute()
        if self.count is not None:
            response.data = response.data[: self.count]
        return response

    def _match(self, row: dict[str, Any]) -> bool:
        payload = row.get("payload") or {}
        return super()._match({**row, **{f"payload->>{k}": v for k, v in payload.items()}})


class _LimitTable(FakeTable):
    def __getattr__(self, name: str) -> Any:
        return getattr(_LimitQuery(self), name)


def _client(*hidden: bool, same_time: bool = False) -> FakeClient:
    """One daily search and one match per flag, oldest first; ``True`` means wholesale."""
    client = FakeClient()
    for name in ("search_documents", "vendor_listings", "notification_outbox"):
        client.tables[name] = _LimitTable()
    client.table("saved_searches").rows.append(
        {
            "id": "s1",
            "user_id": CUSTOMER_ID,
            "query": "",
            "filters": {},
            "alert_enabled": True,
            "alert_frequency": "daily",
            "last_alerted_at": (NOW - timedelta(days=3)).isoformat(),
        }
    )
    for index, wholesale in enumerate(hidden):
        client.table("search_documents").rows.append(
            {
                "id": f"d{index:05d}",
                "entity_id": f"l{index:05d}",
                "entity_kind": "listing",
                "is_public": True,
                "updated_at": _changed(0 if same_time else index),
            }
        )
        client.table("vendor_listings").rows.append({"id": f"l{index:05d}", "wholesale": wholesale})
    client.table("search_documents").rows.reverse()  # the tick must ask for the order itself
    return client


def _changed(index: int) -> str:
    return (NOW - timedelta(days=2) + timedelta(seconds=index)).isoformat()


def _run(client: FakeClient, after: timedelta = timedelta()) -> int:
    result = TickResult()
    run_saved_search_alerts(client, now=NOW + after, result=result)
    return result.saved_search_enqueued


def _checkpoint(client: FakeClient) -> str:
    return str(client.table("saved_searches").rows[0]["last_alerted_at"])


def _counts(client: FakeClient) -> list[int]:
    return [row["payload"]["match_count"] for row in client.table("notification_outbox").rows]


@pytest.mark.parametrize("same_time", [False, True])
@pytest.mark.parametrize("hidden", [200, 450])
def test_a_visible_match_behind_200_hidden_ones_is_found(hidden: int, same_time: bool) -> None:
    client = _client(*[True] * hidden, False, same_time=same_time)
    assert _run(client) == 1
    assert _counts(client) == [1]
    assert _checkpoint(client) == NOW.isoformat()


def test_a_run_that_stops_at_the_limit_carries_on_next_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(internal_retention, "SEARCH_PAGES", 2)
    client = _client(*[True] * 450, False)
    assert _run(client) == 0
    assert _checkpoint(client) == _changed(399)  # the last one looked at, not "now"
    assert _run(client, timedelta(minutes=10)) == 1
    assert _counts(client) == [1]


def test_enough_visible_matches_leaves_the_unread_ones_for_later() -> None:
    client = _client(*[False] * 250)
    assert _run(client) == 1
    assert _counts(client) == [internal_retention.MATCH_CAP]
    assert _checkpoint(client) == _changed(199)
    # The outbox stamps rows itself; the fake does not.
    client.table("notification_outbox").rows[0]["created_at"] = NOW.isoformat()
    # An hour later the checkpoint is old, but a daily search was just alerted.
    assert _run(client, timedelta(hours=1)) == 0
    assert _checkpoint(client) == _changed(199)
    assert _run(client, timedelta(days=1)) == 1
    assert _counts(client) == [50, 50]
    assert _checkpoint(client) == (NOW + timedelta(days=1)).isoformat()


def test_a_bulk_update_bigger_than_the_limit_is_read_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(internal_retention, "SEARCH_PAGES", 1)
    client = _client(*[True] * 250, False, same_time=True)
    assert _run(client) == 1


def test_one_searchs_recent_alert_does_not_hold_back_another() -> None:
    client = _client(False)
    searches = client.table("saved_searches").rows
    searches.append({**searches[0], "id": "s2", "user_id": "u2"})
    client.table("notification_outbox").rows.append(
        {
            "id": "n1",
            "template": "saved_search_alert",
            "payload": {"saved_search_id": "s1"},
            "created_at": NOW.isoformat(),
        }
    )
    assert _run(client) == 1
    sent = client.table("notification_outbox").rows[-1]["payload"]
    assert sent["saved_search_id"] == "s2"


def test_a_listing_changed_between_two_pages_is_alerted_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(*[True] * 250, False)
    late = client.table("search_documents").rows[0]  # the newest, visible one
    pages = internal_retention._shown_to_shoppers

    def edited_mid_scan(db: Any, matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
        late["updated_at"] = (NOW + timedelta(seconds=1)).isoformat()
        return pages(db, matches)

    monkeypatch.setattr(internal_retention, "_shown_to_shoppers", edited_mid_scan)
    assert _run(client) == 0  # changed after this run started: not this run's to report
    assert _checkpoint(client) == NOW.isoformat()
    monkeypatch.setattr(internal_retention, "_shown_to_shoppers", pages)
    assert _run(client, timedelta(days=1)) == 1
    assert _run(client, timedelta(days=2)) == 0
    assert _counts(client) == [1]


def test_a_second_instant_alert_the_same_day_has_its_own_key() -> None:
    client = _client(False)
    search = client.table("saved_searches").rows[0]
    search["alert_frequency"] = "instant"
    assert _run(client) == 1
    client.table("notification_outbox").rows[0]["created_at"] = NOW.isoformat()
    client.table("search_documents").rows[0]["updated_at"] = (NOW + timedelta(hours=1)).isoformat()
    assert _run(client, timedelta(hours=2)) == 1
    keys = [row["dedupe_key"] for row in client.table("notification_outbox").rows]
    assert len(set(keys)) == 2


def test_a_lost_checkpoint_write_does_not_lose_later_changes() -> None:
    client = _client(False)
    before = _checkpoint(client)
    assert _run(client) == 1
    client.table("saved_searches").rows[0]["last_alerted_at"] = before  # the write was lost
    client.table("notification_outbox").rows[0]["created_at"] = NOW.isoformat()
    client.table("search_documents").rows.append(
        {
            "id": "d99999",
            "entity_id": "l99999",
            "entity_kind": "listing",
            "is_public": True,
            "updated_at": (NOW + timedelta(hours=1)).isoformat(),
        }
    )
    client.table("vendor_listings").rows.append({"id": "l99999", "wholesale": False})
    assert _run(client, timedelta(days=1)) == 0  # already queued: not counted twice
    assert _checkpoint(client) == NOW.isoformat()  # where that alert's scan ended
    client.table("notification_outbox").rows[0]["created_at"] = before
    assert _run(client, timedelta(days=2)) == 1
    assert _counts(client) == [1, 1]
