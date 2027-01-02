"""Admin vendor KYC moderation endpoints (Day 35–36)."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from fastapi.testclient import TestClient

MODERATOR_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
KYC_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
OTHER_KYC_ID = "cccccccc-9999-4999-8999-cccccccccccc"
VALID_TOKEN = "valid.jwt.token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "update"
        self._payload = payload
        return self

    def execute(self) -> MagicMock:
        if self._pending_op == "update":
            assert isinstance(self._payload, dict)
            updated: list[dict[str, Any]] = []
            for row in self._parent.rows:
                if all(
                    row.get(column) == value for op, column, value in self._filters if op == "eq"
                ):
                    row.update(self._payload)
                    updated.append(dict(row))
            return MagicMock(data=updated)

        rows = self._apply_filters(self._parent.rows)
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)

    def _apply_filters(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered = rows
        for op, column, value in self._filters:
            if op == "eq":
                filtered = [row for row in filtered if row.get(column) == value]
            elif op == "in":
                allowed = set(value)
                filtered = [row for row in filtered if row.get(column) in allowed]
        return filtered


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)


class FakeKycStorage:
    def __init__(self) -> None:
        self.objects: set[str] = set()

    def from_(self, bucket: str) -> FakeKycStorage:
        assert bucket == "kyc-docs"
        return self

    def exists(self, path: str) -> bool:
        return path in self.objects


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "vendors": FakeTable(),
            "vendor_businesses": FakeTable(),
            "kyc_records": FakeTable(),
            "audit_log": FakeTable(),
            "notification_outbox": FakeTable(),
        }
        self.storage = FakeKycStorage()

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


@pytest.fixture
def api_client() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def fake_client(monkeypatch: pytest.MonkeyPatch) -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    wrapper = MagicMock()
    wrapper.client = client
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.routers.admin_vendors.get_supabase_client", lambda: wrapper)
    monkeypatch.setattr("app.routers.admin_kyc.get_supabase_client", lambda: wrapper)
    monkeypatch.setattr(
        "app.services.kyc.state_machine.get_supabase_service_client",
        lambda: wrapper,
    )
    return client


ALL_CHECKS = {
    "nrc_legible": True,
    "name_matches": True,
    "selfie_matches": True,
    "not_expired": True,
}


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {VALID_TOKEN}"}


def _mock_auth(monkeypatch: pytest.MonkeyPatch, roles: frozenset[str]) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": MODERATOR_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda user_id, service_client: roles if user_id == MODERATOR_ID else frozenset(),
    )


def _mock_audit_insert(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    inserted: list[dict[str, Any]] = []

    class FakeQuery:
        def __init__(self, row: dict[str, Any]) -> None:
            self._row = row

        def execute(self) -> MagicMock:
            inserted.append(self._row)
            return MagicMock(data=[{**self._row, "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"}])

    class FakeTable:
        def insert(self, row: dict[str, Any]) -> FakeQuery:
            return FakeQuery(row)

    service_client = MagicMock()

    def table_side_effect(name: str) -> Any:
        if name == "audit_log":
            return FakeTable()
        return MagicMock()

    service_client.client.table.side_effect = table_side_effect
    monkeypatch.setattr(
        "app.core.admin_audit.get_supabase_service_client",
        lambda: service_client,
    )
    return inserted


def _seed_vendor_queue(fake: FakeSupabaseClient) -> None:
    now = datetime.now(UTC).isoformat()
    paths = [f"kyc/{VENDOR_ID}/nrc-1700000000", f"kyc/{VENDOR_ID}/selfie-1700000001"]
    fake.storage.objects.update(paths)
    fake.tables["vendors"].rows.append(
        {
            "id": VENDOR_ID,
            "owner_user_id": MODERATOR_ID,
            "slug": "acme-shop",
            "display_name": "Acme Shop",
            "status": "pending_kyc",
            "kyc_tier": None,
            "updated_at": now,
        }
    )
    fake.tables["kyc_records"].rows.append(
        {
            "id": KYC_ID,
            "vendor_id": VENDOR_ID,
            "tier": 1,
            "status": "submitted",
            "doc_storage_paths": paths,
            "momo_name_match": None,
            "reviewer_notes": None,
            "reviewed_by": None,
            "reviewed_at": None,
            "decision_reason": None,
            "lifecycle_reason": None,
            "updated_at": now,
        }
    )


def test_list_pending_vendors(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    _seed_vendor_queue(fake_client)

    response = api_client.get("/admin/vendors?status=pending", headers=_auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["vendor_id"] == VENDOR_ID
    assert body[0]["kyc_record_id"] == KYC_ID


def test_patch_vendor_approve_dispatches_n8n(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"superadmin"}))
    _mock_audit_insert(monkeypatch)
    _seed_vendor_queue(fake_client)
    scheduled: list[tuple[str, dict[str, Any]]] = []

    def capture_schedule(
        background_tasks: Any,
        *,
        event: str,
        data: dict[str, Any],
        settings: Any = None,
    ) -> None:
        _ = background_tasks, settings
        scheduled.append((event, data))

    decisions: list[dict[str, Any]] = []
    monkeypatch.setattr("app.routers.admin_vendors.schedule_n8n_webhook", capture_schedule)
    monkeypatch.setattr(
        "app.routers.admin_vendors.transition_approve",
        lambda **kwargs: {
            "vendor": {"id": VENDOR_ID, "status": "active", "kyc_tier": 1},
            "kyc_record": {"id": KYC_ID, "status": "approved", "tier": 1},
        },
    )

    def capture_decision(**kwargs: Any) -> Any:
        decisions.append(kwargs)
        return type(
            "Resp",
            (),
            {
                "kyc_record_id": KYC_ID,
                "vendor_id": VENDOR_ID,
                "vendor_status": "active",
                "kyc_record_status": "approved",
                "notification_enqueued": True,
            },
        )()

    monkeypatch.setattr("app.routers.admin_vendors._handle_kyc_decision", capture_decision)

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status",
        headers=_auth_headers(),
        json={"action": "approve", "checklist": ALL_CHECKS, "kyc_record_id": KYC_ID},
    )
    assert response.status_code == 200
    assert scheduled
    assert scheduled[0][0] == "vendor.kyc_updated"
    assert scheduled[0][1]["status"] == "approved"
    # The reviewer's four checks are recorded with the decision (audit evidence).
    assert decisions[0]["review_checklist"] == ALL_CHECKS
    assert decisions[0]["action"] == "admin.vendors.approve_kyc"


def test_patch_vendor_approve_fails_if_document_disappeared(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _seed_vendor_queue(fake_client)
    fake_client.storage.objects.remove(f"kyc/{VENDOR_ID}/selfie-1700000001")
    approve = MagicMock()
    monkeypatch.setattr("app.routers.admin_vendors.transition_approve", approve)

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status",
        headers=_auth_headers(),
        json={"action": "approve", "checklist": ALL_CHECKS, "kyc_record_id": KYC_ID},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "kyc_document_missing"
    approve.assert_not_called()
    assert fake_client.tables["vendors"].rows[0]["status"] == "pending_kyc"
    assert fake_client.tables["kyc_records"].rows[0]["status"] == "submitted"
    assert fake_client.tables["notification_outbox"].rows == []


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        # An older page that does not say which submission it showed.
        ({"action": "approve", "checklist": ALL_CHECKS}, 422, "kyc_record_required"),
        # The shop sent new photos while the old ones were on screen.
        (
            {"action": "approve", "checklist": ALL_CHECKS, "kyc_record_id": OTHER_KYC_ID},
            409,
            "kyc_record_changed",
        ),
        (
            {"action": "reject", "reason": "Blurred photo", "kyc_record_id": OTHER_KYC_ID},
            409,
            "kyc_record_changed",
        ),
    ],
)
def test_decision_needs_the_submission_that_was_viewed(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    body: dict[str, object],
    status: int,
    code: str,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _seed_vendor_queue(fake_client)
    decide = MagicMock()
    monkeypatch.setattr("app.routers.admin_vendors.transition_approve", decide)
    monkeypatch.setattr("app.routers.admin_vendors.transition_reject", decide)

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status", headers=_auth_headers(), json=body
    )
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    decide.assert_not_called()


def test_vendor_kyc_detail_rejects_foreign_document_path(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    _seed_vendor_queue(fake_client)
    fake_client.tables["kyc_records"].rows[0]["doc_storage_paths"][0] = (
        "kyc/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb/nrc-1700000000"
    )

    response = api_client.get(f"/admin/vendors/{VENDOR_ID}/kyc", headers=_auth_headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "kyc_documents_invalid"


def test_vendor_kyc_detail_shows_incomplete_record_without_documents(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    _seed_vendor_queue(fake_client)
    fake_client.tables["kyc_records"].rows[0]["doc_storage_paths"] = []

    response = api_client.get(f"/admin/vendors/{VENDOR_ID}/kyc", headers=_auth_headers())
    assert response.status_code == 200, response.text
    assert response.headers.get("cache-control") == "no-store"
    assert response.json()["documents"] == []
    assert response.json()["docs_available"] is False


def test_patch_vendor_reject_requires_reason(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    _mock_audit_insert(monkeypatch)
    _seed_vendor_queue(fake_client)

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status",
        headers=_auth_headers(),
        json={"action": "reject"},
    )
    assert response.status_code == 422


def test_vendor_endpoints_forbid_customer(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"customer"}))
    _seed_vendor_queue(fake_client)

    assert (
        api_client.get("/admin/vendors?status=pending", headers=_auth_headers()).status_code == 403
    )
    assert (
        api_client.patch(
            f"/admin/vendors/{VENDOR_ID}/status",
            headers=_auth_headers(),
            json={"action": "approve", "kyc_record_id": KYC_ID},
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "checklist",
    [None, {}, {**ALL_CHECKS, "selfie_matches": False}, {**ALL_CHECKS, "not_expired": False}],
    ids=["absent", "empty", "no-selfie", "expired"],
)
def test_patch_vendor_approve_refused_without_full_checklist(
    checklist: dict[str, bool] | None,
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _seed_vendor_queue(fake_client)
    approve = MagicMock()
    monkeypatch.setattr("app.routers.admin_vendors.transition_approve", approve)
    body: dict[str, object] = {"action": "approve", "kyc_record_id": KYC_ID}
    if checklist is not None:
        body["checklist"] = checklist

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status", headers=_auth_headers(), json=body
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "kyc_checklist_incomplete"
    approve.assert_not_called()
    assert fake_client.tables["vendors"].rows[0]["status"] == "pending_kyc"


def test_patch_vendor_approve_refuses_licence_tier_without_licence_details(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _seed_vendor_queue(fake_client)
    fake_client.tables["kyc_records"].rows[0]["tier"] = 2
    approve = MagicMock()
    monkeypatch.setattr("app.routers.admin_vendors.transition_approve", approve)

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status",
        headers=_auth_headers(),
        json={"action": "approve", "checklist": ALL_CHECKS, "kyc_record_id": KYC_ID},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "kyc_licence_required"
    approve.assert_not_called()


def test_patch_vendor_approve_is_admin_only(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    _seed_vendor_queue(fake_client)
    approve = MagicMock()
    monkeypatch.setattr("app.routers.admin_vendors.transition_approve", approve)

    response = api_client.patch(
        f"/admin/vendors/{VENDOR_ID}/status",
        headers=_auth_headers(),
        json={"action": "approve", "checklist": ALL_CHECKS, "kyc_record_id": KYC_ID},
    )
    assert response.status_code == 403
    approve.assert_not_called()


def test_patch_vendor_checklist_rejects_unknown_or_non_bool_items(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _seed_vendor_queue(fake_client)
    for bad in ({**ALL_CHECKS, "extra": True}, {**ALL_CHECKS, "not_expired": "yes"}):
        response = api_client.patch(
            f"/admin/vendors/{VENDOR_ID}/status",
            headers=_auth_headers(),
            json={"action": "approve", "checklist": bad, "kyc_record_id": KYC_ID},
        )
        assert response.status_code == 422


BIZ_1 = "b1b1b1b1-b1b1-b1b1-b1b1-b1b1b1b1b1b1"
BIZ_2 = "b2b2b2b2-b2b2-b2b2-b2b2-b2b2b2b2b2b2"


def test_admin_clears_and_reassigns_business_tpin(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _mock_audit_insert(monkeypatch)
    rows = fake_client.tables["vendor_businesses"].rows
    rows.append({"id": BIZ_1, "tpin": "1002003004", "tpin_verified_at": "x"})
    rows.append({"id": BIZ_2, "tpin": None})

    # Reassigning a TPIN another business holds is refused (admin sees the holder id).
    blocked = api_client.put(
        f"/admin/vendors/businesses/{BIZ_2}/tpin",
        headers=_auth_headers(),
        json={"tpin": "1002003004", "reason": "wrong shop typed it"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["details"]["holder_business_id"] == BIZ_1
    assert rows[1]["tpin"] is None

    # Clear it on the holder, then set it on the right business.
    cleared = api_client.put(
        f"/admin/vendors/businesses/{BIZ_1}/tpin",
        headers=_auth_headers(),
        json={"tpin": None, "reason": "wrong shop typed it"},
    )
    assert cleared.status_code == 200, cleared.text
    assert rows[0]["tpin"] is None and rows[0]["tpin_verified_at"] is None
    ok = api_client.put(
        f"/admin/vendors/businesses/{BIZ_2}/tpin",
        headers=_auth_headers(),
        json={"tpin": "1002003004", "reason": "wrong shop typed it"},
    )
    assert ok.status_code == 200, ok.text
    assert rows[1]["tpin"] == "1002003004"


def test_admin_tpin_needs_reason_and_valid_digits(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"admin"}))
    _mock_audit_insert(monkeypatch)
    fake_client.tables["vendor_businesses"].rows.append({"id": BIZ_1, "tpin": None})
    for body in ({"tpin": "1002003004"}, {"tpin": "12", "reason": "typo fix ok"}):
        response = api_client.put(
            f"/admin/vendors/businesses/{BIZ_1}/tpin", headers=_auth_headers(), json=body
        )
        assert response.status_code in (400, 422)
    assert fake_client.tables["vendor_businesses"].rows[0]["tpin"] is None


def test_moderator_cannot_change_business_tpin(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    _mock_audit_insert(monkeypatch)
    fake_client.tables["vendor_businesses"].rows.append({"id": BIZ_1, "tpin": None})
    response = api_client.put(
        f"/admin/vendors/businesses/{BIZ_1}/tpin",
        headers=_auth_headers(),
        json={"tpin": "1002003004", "reason": "should be refused"},
    )
    assert response.status_code == 403
    assert fake_client.tables["vendor_businesses"].rows[0]["tpin"] is None


def test_opening_id_photos_from_the_queue_is_recorded(
    api_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_auth(monkeypatch, frozenset({"moderator"}))
    inserted = _mock_audit_insert(monkeypatch)
    _seed_vendor_queue(fake_client)

    response = api_client.get(f"/admin/vendors/{VENDOR_ID}/kyc", headers=_auth_headers())

    assert response.status_code == 200, response.text
    assert [(row["action"], row["actor"], row["entity_id"]) for row in inserted] == [
        ("admin.kyc.view_documents", MODERATOR_ID, KYC_ID)
    ]
    assert inserted[0]["after"] == {
        "vendor_id": VENDOR_ID,
        "document_types": ["nrc", "selfie"],
    }
