"""Follow-up to the cross-owner matrix: ticket wallet ownership.

Two shapes live in the wallet router:

* detail / horizon read through the service-role PostgREST client and scope the query
  with ``holder_user_id = caller``;
* cancel-policy / cancel / reschedule-opt-out run raw SQL (``run_sql_script``) whose
  WHERE clause must carry ``t.holder_user_id = <caller>``.

For the raw SQL there is no Postgres in unit tests, so the fake plays the database:
it returns the ticket only when the statement is scoped to the ticket's real holder,
and it answers EVERY unscoped statement with the holder's row (a leak). Any statement
that is not a pure read is recorded so a refused request can be shown to have written
nothing.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER, STRANGER = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
TICKET = "77777777-7777-7777-7777-777777777777"
EVENT, ORDER, ITEM = (
    "55555555-5555-5555-5555-555555555555",
    "66666666-6666-6666-6666-666666666666",
    "88888888-8888-8888-8888-888888888888",
)
HOLDER_RE = re.compile(r"t\.holder_user_id\s*=\s*'([0-9a-f-]{36})'")


class _SqlDb:
    """Stands in for ``run_sql_script``; holder row only for a holder-scoped statement."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    def __call__(self, script: str) -> Any:
        self.statements.append(script)
        if "FROM public.tickets t" in script and "JOIN public.event_instances" in script:
            scoped_to = HOLDER_RE.search(script)
            if scoped_to is not None and scoped_to.group(1) != OWNER:
                return SimpleNamespace(ok=True, rows=[], error="")
            # Scoped to the holder, or NOT scoped at all (a leak): serve the row.
            row = "|".join(
                [TICKET, "issued", OWNER, ITEM, "2099-01-01T10:00:00+00:00", EVENT, ORDER]
                + ["1", "10000", OWNER, "0", "false"]
            )
            return SimpleNamespace(ok=True, rows=[row], error="")
        return SimpleNamespace(ok=True, rows=[], error="")

    def writes(self) -> list[str]:
        return [
            s
            for s in self.statements
            if re.search(r"\b(INSERT|UPDATE|DELETE)\b", s) and "FROM public.tickets t" not in s
        ]


def _wallet_fake() -> RecordingClient:
    return RecordingClient(
        {
            "tickets": [
                {
                    "id": TICKET,
                    "status": "issued",
                    "holder_name": "Alice",
                    "qr_secret": "a-secret-of-some-length",
                    "pin_hash": None,
                    "instance_id": "inst-1",
                    "ticket_type_id": "type-1",
                    "holder_user_id": OWNER,
                    "order_item_id": ITEM,
                }
            ]
        }
    )


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Any:
    def build(user: str) -> tuple[TestClient, RecordingClient, _SqlDb]:
        fake, sql = _wallet_fake(), _SqlDb()
        app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
        monkeypatch.setattr("app.services.events.buyer_cancellation.run_sql_script", sql)
        return TestClient(app, raise_server_exceptions=False), fake, sql

    return build


@pytest.mark.parametrize("suffix", ["", "/horizon"])
def test_other_customer_cannot_read_ticket(harness: Any, suffix: str) -> None:
    client, fake, _ = harness(STRANGER)
    with client:
        resp = client.get(f"/account/tickets/{TICKET}{suffix}", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"].endswith("not_found")
    assert fake.writes == []


def test_other_customer_cannot_see_cancel_policy(harness: Any) -> None:
    client, _, sql = harness(STRANGER)
    with client:
        resp = client.get(f"/account/tickets/{TICKET}/cancel-policy", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"].endswith("not_found")
    assert sql.writes() == []


@pytest.mark.parametrize("suffix", ["/cancel", "/reschedule-opt-out"])
def test_other_customer_cannot_cancel_or_opt_out(harness: Any, suffix: str) -> None:
    client, _, sql = harness(STRANGER)
    with client:
        resp = client.post(f"/account/tickets/{TICKET}{suffix}", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"].endswith("not_found")
    assert sql.writes() == [], "a refused cancel must not touch tickets, ledger or refunds"


def test_holder_controls_cancel_and_opt_out_reach_the_service(harness: Any) -> None:
    """The holder's cancel / opt-out run the holder-scoped lookup and are not refused 404."""
    client, _, sql = harness(OWNER)
    with client:
        cancel = client.post(f"/account/tickets/{TICKET}/cancel", headers=AUTH)
        opt_out = client.post(f"/account/tickets/{TICKET}/reschedule-opt-out", headers=AUTH)
    for resp in (cancel, opt_out):
        assert resp.status_code != 404, resp.text
        assert resp.status_code != 403, resp.text
    lookups = [q for q in sql.statements if "FROM public.tickets t" in q]
    assert len(lookups) >= 2
    assert all(f"t.holder_user_id = '{OWNER}'" in q for q in lookups)


def test_holder_controls_horizon_and_cancel_policy(harness: Any) -> None:
    """Guards against the refusals above passing because the routes never work."""
    client, _, _ = harness(OWNER)
    with client:
        horizon = client.get(f"/account/tickets/{TICKET}/horizon", headers=AUTH)
        policy = client.get(f"/account/tickets/{TICKET}/cancel-policy", headers=AUTH)
    assert horizon.status_code == 200, horizon.text
    assert policy.status_code == 200, policy.text
    assert policy.json()["ticket_id"] == TICKET
