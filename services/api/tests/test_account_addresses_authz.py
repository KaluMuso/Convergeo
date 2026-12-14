"""Follow-up to the cross-owner matrix: account address ownership.

The address routes read through a user-scoped client, so Postgres RLS is the first
barrier. The handlers repeat the check (`_ensure_address_owner`) as defence in
depth. These tests serve the OTHER customer's row to the caller, as if RLS did not
exist, and require the handler itself to refuse and to write nothing.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER, STRANGER = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
ADDRESS = "99999999-9999-9999-9999-999999999999"


def _seed() -> RecordingClient:
    return RecordingClient(
        {
            "addresses": [
                {
                    "id": ADDRESS,
                    "user_id": OWNER,
                    "label": "Home",
                    "landmark": "Opposite the blue gate",
                    "lat": None,
                    "lng": None,
                    "phone": None,
                    "area_slug": None,
                    "address_type": "home",
                }
            ],
            "orders": [],
        }
    )


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Any:
    def build(user: str) -> tuple[TestClient, RecordingClient]:
        fake = _seed()
        app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
        monkeypatch.setattr("app.routers.account.get_user_client", lambda token: fake)
        return TestClient(app, raise_server_exceptions=False), fake

    return build


def test_other_customer_cannot_read_address(harness: Any) -> None:
    client, fake = harness(STRANGER)
    with client:
        resp = client.get(f"/account/addresses/{ADDRESS}", headers=AUTH)
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"]["code"] == "forbidden"
    assert fake.writes == []


def test_other_customer_cannot_patch_address(harness: Any) -> None:
    client, fake = harness(STRANGER)
    with client:
        resp = client.patch(
            f"/account/addresses/{ADDRESS}", headers=AUTH, json={"landmark": "Hijacked drop-off"}
        )
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"]["code"] == "forbidden"
    assert fake.writes_to("addresses") == []


def test_other_customer_cannot_delete_address(harness: Any) -> None:
    client, fake = harness(STRANGER)
    with client:
        resp = client.delete(f"/account/addresses/{ADDRESS}", headers=AUTH)
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"]["code"] == "forbidden"
    assert fake.writes_to("addresses") == []


def test_owner_controls_read_patch_delete(harness: Any) -> None:
    """Guards against the refusals above passing because the routes never work."""
    client, fake = harness(OWNER)
    with client:
        got = client.get(f"/account/addresses/{ADDRESS}", headers=AUTH)
        patched = client.patch(
            f"/account/addresses/{ADDRESS}", headers=AUTH, json={"landmark": "New landmark"}
        )
        deleted = client.delete(f"/account/addresses/{ADDRESS}", headers=AUTH)
    assert got.status_code == 200, got.text
    assert patched.status_code == 200, patched.text
    assert deleted.status_code == 204, deleted.text
    ops = [op for op, table, _ in fake.writes if table == "addresses"]
    assert ops == ["update", "delete"]
