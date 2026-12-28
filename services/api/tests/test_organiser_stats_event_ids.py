"""Event ids on the organiser stats and roster pages must be real UUIDs.

A malformed id is refused before anything reaches the database, the ownership check
comes before the stats queries, and a failed query never puts database text in the reply.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from app.routers.organiser_stats import _is_uuid, _sql_uuid
from app.services.db import SqlResult
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
EVENT = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
OTHER_VENDOR = "cccccccc-cccc-cccc-cccc-cccccccccccc"

BAD_IDS = [
    "not-a-uuid",
    "x' OR '1'='1",
    "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee'; --",
    "{eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee}",
    "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
    "urn:uuid:eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
]
WITH_NEWLINE = EVENT + "\n"
# Other spellings of a real UUID. The stats route (typed as UUID) rewrites these to the
# canonical form before use; the roster route refuses them. Neither passes raw text on.
SPELLINGS = BAD_IDS[3:]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    app = make_app(monkeypatch, RecordingClient(), user_id=OWNER, roles=frozenset({"vendor"}))
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.mark.parametrize("bad", BAD_IDS)
def test_sql_uuid_refuses_anything_that_is_not_a_uuid(bad: str) -> None:
    assert not _is_uuid(bad)
    with pytest.raises(ValueError):
        _sql_uuid(bad)


def test_a_trailing_newline_is_not_a_uuid() -> None:
    assert not _is_uuid(WITH_NEWLINE)
    with pytest.raises(ValueError):
        _sql_uuid(WITH_NEWLINE)


def test_instance_filter_with_trailing_newline_is_refused(client: TestClient) -> None:
    with patch("app.routers.organiser_stats.run_sql_script") as run_sql:
        response = client.get(
            f"/organiser/events/{EVENT}/roster", params={"instance_id": WITH_NEWLINE}, headers=AUTH
        )
    assert response.status_code == 422
    run_sql.assert_not_called()


def test_sql_uuid_accepts_a_canonical_uuid() -> None:
    assert _sql_uuid(EVENT) == f"'{EVENT}'::uuid"


@pytest.mark.parametrize("bad", BAD_IDS[:3])
def test_malformed_id_on_stats_never_reaches_the_database(client: TestClient, bad: str) -> None:
    with patch("app.routers.organiser_stats.run_sql_script") as run_sql:
        response = client.get(f"/organiser/events/{bad}/stats", headers=AUTH)
    assert response.status_code in (404, 422)
    run_sql.assert_not_called()


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_other_spellings_reach_the_database_only_in_canonical_form(
    client: TestClient, spelling: str
) -> None:
    run = _scripted(OTHER_VENDOR, fail_after_ownership=False)
    with patch("app.routers.organiser_stats.run_sql_script", run):
        client.get(f"/organiser/events/{spelling}/stats", headers=AUTH)
    assert run.seen, "the route should have reached the database with the canonical id"
    for script in run.seen:
        assert spelling not in script
        assert "{" not in script.split("WHERE")[-1]


@pytest.mark.parametrize("bad", BAD_IDS)
def test_malformed_id_on_roster_never_reaches_the_database(client: TestClient, bad: str) -> None:
    with patch("app.routers.organiser_stats.run_sql_script") as run_sql:
        response = client.get(f"/organiser/events/{bad}/roster", headers=AUTH)
    assert response.status_code in (404, 422)
    run_sql.assert_not_called()


def test_malformed_instance_filter_never_reaches_the_database(client: TestClient) -> None:
    with patch("app.routers.organiser_stats.run_sql_script") as run_sql:
        response = client.get(
            f"/organiser/events/{EVENT}/roster",
            params={"instance_id": "x' OR '1'='1"},
            headers=AUTH,
        )
    assert response.status_code == 422
    run_sql.assert_not_called()


def _scripted(event_owner: str, *, fail_after_ownership: bool) -> Any:
    seen: list[str] = []

    def run(script: str) -> SqlResult:
        seen.append(script)
        if "FROM public.vendors" in script:
            return SqlResult(ok=True, rows=[VENDOR])
        if "FROM public.events" in script:
            return SqlResult(ok=True, rows=[f"{event_owner}|published"])
        if fail_after_ownership:
            return SqlResult(ok=False, rows=[], error="SECRET-DB-TEXT relation tickets")
        return SqlResult(ok=True, rows=[])

    run.seen = seen  # type: ignore[attr-defined]
    return run


def test_another_organisers_event_is_refused_before_any_stats_query(client: TestClient) -> None:
    run = _scripted(OTHER_VENDOR, fail_after_ownership=False)
    with patch("app.routers.organiser_stats.run_sql_script", run):
        response = client.get(f"/organiser/events/{EVENT}/stats", headers=AUTH)
    assert response.status_code == 403
    assert len(run.seen) == 2  # vendor lookup and ownership lookup only


def test_failed_query_does_not_return_database_text(client: TestClient) -> None:
    run = _scripted(VENDOR, fail_after_ownership=True)
    with patch("app.routers.organiser_stats.run_sql_script", run):
        response = client.get(f"/organiser/events/{EVENT}/stats", headers=AUTH)
    assert response.status_code == 500
    assert "SECRET-DB-TEXT" not in response.text
    assert "relation" not in response.text


def test_failed_roster_query_does_not_return_database_text(client: TestClient) -> None:
    run = _scripted(VENDOR, fail_after_ownership=True)
    with patch("app.routers.organiser_stats.run_sql_script", run):
        response = client.get(f"/organiser/events/{EVENT}/roster", headers=AUTH)
    assert response.status_code == 500
    assert "SECRET-DB-TEXT" not in response.text
