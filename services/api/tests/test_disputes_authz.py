"""C-T2 (B2 gap A2): a customer cannot open or read a dispute on another customer's order.

The disputes API runs on the service-role client, so RLS is bypassed; only the
service-layer ownership checks stand between a stranger and someone else's order.
An open dispute freezes the vendor's escrow release, so the failure mode that
matters is a stranger CREATING one, not just reading one.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER, STRANGER = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
VENDOR_OWNER, VENDOR = (
    "33333333-3333-3333-3333-333333333333",
    "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
)
OTHER_VENDOR_OWNER = "44444444-4444-4444-4444-444444444444"
ORDER = "dddddddd-dddd-dddd-dddd-dddddddddddd"
DISPUTE = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"


def _seed(*, with_dispute: bool = True) -> RecordingClient:
    tables: dict[str, list[dict[str, object]]] = {
        "orders": [{"id": ORDER, "customer_id": OWNER, "vendor_id": VENDOR, "status": "delivered"}],
        "vendors": [
            {"id": VENDOR, "owner_user_id": VENDOR_OWNER, "status": "active"},
            {
                "id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
                "owner_user_id": OTHER_VENDOR_OWNER,
                "status": "active",
            },
        ],
        "disputes": [],
    }
    if with_dispute:
        tables["disputes"] = [
            {
                "id": DISPUTE,
                "order_id": ORDER,
                "opener_user_id": OWNER,
                "status": "open",
                "evidence_paths": [f"{OWNER}/{ORDER}/secret-evidence.jpg"],
                "vendor_response": None,
                "admin_decision": None,
                "created_at": "2026-07-10T00:00:00Z",
                "updated_at": "2026-07-10T00:00:00Z",
            }
        ]
    return RecordingClient(tables)


def _client(
    monkeypatch: pytest.MonkeyPatch, fake: RecordingClient, user: str, role: str
) -> TestClient:
    app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({role}))
    return TestClient(app, raise_server_exceptions=False)


def test_other_customer_cannot_open_dispute_on_foreign_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _seed(with_dispute=False)
    with _client(monkeypatch, fake, STRANGER, "customer") as client:
        resp = client.post(
            f"/disputes/orders/{ORDER}",
            headers=AUTH,
            json={"description": "I want this order frozen", "evidence_paths": []},
        )
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"] == "not_found"
    # No dispute row, no audit row, no escrow hold, nothing written at all.
    assert fake.writes == [], f"stranger caused writes: {fake.writes}"


def test_owner_can_open_dispute_control(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: the same request from the order's customer reaches the insert."""
    fake = _seed(with_dispute=False)
    with _client(monkeypatch, fake, OWNER, "customer") as client:
        resp = client.post(
            f"/disputes/orders/{ORDER}",
            headers=AUTH,
            json={"description": "Item never arrived", "evidence_paths": []},
        )
    assert resp.status_code == 200, resp.text
    assert fake.writes_to("disputes"), "owner's dispute was not inserted: fixture is wrong"


def test_other_customer_get_dispute_by_id_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed()
    with _client(monkeypatch, fake, STRANGER, "customer") as client:
        resp = client.get(f"/disputes/{DISPUTE}", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert "secret-evidence" not in resp.text
    assert fake.writes == []


def test_other_customer_get_dispute_by_order_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed()
    with _client(monkeypatch, fake, STRANGER, "customer") as client:
        resp = client.get(f"/disputes/orders/{ORDER}", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert "secret-evidence" not in resp.text
    assert fake.writes == []


def test_other_vendor_cannot_read_dispute_on_foreign_order(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed()
    with _client(monkeypatch, fake, OTHER_VENDOR_OWNER, "vendor") as client:
        by_id = client.get(f"/disputes/{DISPUTE}", headers=AUTH)
        by_order = client.get(f"/disputes/orders/{ORDER}", headers=AUTH)
    assert by_id.status_code == 404, by_id.text
    assert by_order.status_code == 404, by_order.text
    assert "secret-evidence" not in by_id.text + by_order.text


def test_dispute_party_reads_are_not_blocked_control(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: the order customer and its own vendor can read (so the 404s mean something)."""
    fake = _seed()
    with _client(monkeypatch, fake, OWNER, "customer") as client:
        assert client.get(f"/disputes/{DISPUTE}", headers=AUTH).status_code == 200
    with _client(monkeypatch, fake, VENDOR_OWNER, "vendor") as client:
        assert client.get(f"/disputes/{DISPUTE}", headers=AUTH).status_code == 200


def test_stranger_evidence_path_for_foreign_order_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Evidence paths must live under the opener's own folder (no attaching others' files)."""
    fake = _seed(with_dispute=False)
    with _client(monkeypatch, fake, OWNER, "customer") as client:
        resp = client.post(
            f"/disputes/orders/{ORDER}",
            headers=AUTH,
            json={"description": "x", "evidence_paths": [f"{STRANGER}/{ORDER}/photo.jpg"]},
        )
    assert resp.status_code in (400, 403, 404, 422), resp.text
    assert fake.writes == []


def test_other_vendor_cannot_respond_to_dispute_on_foreign_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _seed()
    with (
        patch("app.services.disputes.service.transition_dispute") as transition,
        _client(monkeypatch, fake, OTHER_VENDOR_OWNER, "vendor") as client,
    ):
        resp = client.post(
            f"/disputes/{DISPUTE}/respond",
            headers=AUTH,
            json={"response_text": "We are happy to refund", "evidence_paths": []},
        )
    assert resp.status_code == 404, resp.text
    transition.assert_not_called()
    assert fake.writes == []


def test_order_vendor_can_respond_control(monkeypatch: pytest.MonkeyPatch) -> None:
    """Control: the order's own vendor reaches the transition (so the 404 above is ownership)."""
    fake = _seed()
    with (
        patch("app.services.disputes.service.transition_dispute") as transition,
        _client(monkeypatch, fake, VENDOR_OWNER, "vendor") as client,
    ):
        client.post(
            f"/disputes/{DISPUTE}/respond",
            headers=AUTH,
            json={"response_text": "We are happy to refund", "evidence_paths": []},
        )
    transition.assert_called_once()


STAFF = "55555555-5555-5555-5555-555555555555"


def _seed_with_history() -> RecordingClient:
    fake = _seed()
    fake.tables["disputes"][0].update(status="resolved_release", admin_decision="staff decision")
    fake.tables["audit_log"] = [
        {
            "entity_type": "dispute",
            "entity_id": DISPUTE,
            "actor": actor,
            "before": {"status": before},
            "after": {"status": after, "note": note},
            "at": f"2026-07-10T0{hour}:00:00Z",
        }
        for hour, (actor, before, after, note) in enumerate(
            [
                (OWNER, "", "open", "Item never arrived"),
                (STAFF, "open", "under_review", "staff escalation"),
                (STAFF, "under_review", "resolved_release", "staff decision"),
            ]
        )
    ]
    return fake


@pytest.mark.parametrize("path", [f"/disputes/{DISPUTE}", f"/disputes/orders/{ORDER}"])
@pytest.mark.parametrize(("user", "role"), [(OWNER, "customer"), (VENDOR_OWNER, "vendor")])
def test_parties_see_the_steps_but_not_staff_notes_or_ids(
    monkeypatch: pytest.MonkeyPatch, path: str, user: str, role: str
) -> None:
    with _client(monkeypatch, _seed_with_history(), user, role) as client:
        resp = client.get(path, headers=AUTH)
    assert resp.status_code == 200, resp.text
    assert STAFF not in resp.text
    assert "staff" not in resp.text
    body = resp.json()
    assert body["admin_decision"] is None
    assert [step["to_status"] for step in body["timeline"]] == [
        "open",
        "under_review",
        "resolved_release",
    ]
    assert [step["note"] for step in body["timeline"]] == ["Item never arrived", None, None]


def test_vendor_dispute_list_has_no_staff_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch, _seed_with_history(), VENDOR_OWNER, "vendor") as client:
        resp = client.get("/disputes/vendor/mine", headers=AUTH)
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 1
    assert STAFF not in resp.text
    assert "staff" not in resp.text


def test_admin_still_sees_staff_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch, _seed_with_history(), STAFF, "admin") as client:
        resp = client.get(f"/disputes/{DISPUTE}", headers=AUTH)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["admin_decision"] == "staff decision"
    assert body["timeline"][1]["note"] == "staff escalation"
    assert body["timeline"][1]["actor"] == STAFF
