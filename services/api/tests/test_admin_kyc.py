from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.main import create_app
from app.routers.admin_kyc import (
    SIGNED_URL_TTL_SECONDS,
    compute_sla_badge,
    sign_kyc_documents,
)
from app.services.kyc.document_evidence import KYC_DOCS_BUCKET
from app.services.kyc.state_machine import transition_submit
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
KYC_OLD_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
KYC_NEW_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
VENDOR_B_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
VALID_TOKEN = "valid.jwt.token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._selected_columns = "*"

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        self._selected_columns = columns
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

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "insert"
        self._payload = payload
        return self

    def upsert(
        self,
        payload: dict[str, Any] | list[dict[str, Any]],
        on_conflict: str | None = None,
    ) -> FakeQuery:
        self._pending_op = "upsert"
        self._payload = payload if isinstance(payload, dict) else payload[0]
        self._on_conflict = on_conflict
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "update"
        self._payload = payload
        return self

    def execute(self) -> MagicMock:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = f"{len(self._parent.rows):08x}-fake-fake-fake-fakefakefake"
            self._parent.rows.append(row)
            return MagicMock(data=[row])

        if self._pending_op == "upsert":
            assert isinstance(self._payload, dict)
            keys = [
                part.strip()
                for part in (getattr(self, "_on_conflict", None) or "user_id,role").split(",")
            ]
            for existing in self._parent.rows:
                if all(existing.get(key) == self._payload.get(key) for key in keys):
                    return MagicMock(data=[dict(existing)])
            row = dict(self._payload)
            self._parent.rows.append(row)
            return MagicMock(data=[row])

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

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)

    def upsert(
        self,
        payload: dict[str, Any] | list[dict[str, Any]],
        on_conflict: str | None = None,
    ) -> FakeQuery:
        return FakeQuery(self, []).upsert(payload, on_conflict=on_conflict)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)


class FakeStorageBucket:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []
        self.batch_calls: list[tuple[list[str], int]] = []
        self.objects: set[str] = set()
        self.failure: Exception | None = None

    def exists(self, path: str) -> bool:
        if self.failure is not None:
            raise self.failure
        return path in self.objects

    def create_signed_url(self, path: str, expires_in: int) -> dict[str, Any]:
        self.calls.append((path, expires_in))
        return {
            "signedURL": f"https://example.supabase.co/storage/v1/object/sign/{KYC_DOCS_BUCKET}/{path}?token=abc",
            "expires_in": expires_in,
        }

    def create_signed_urls(self, paths: list[str], expires_in: int) -> dict[str, Any]:
        self.batch_calls.append((list(paths), expires_in))
        return {
            "data": [
                {
                    "path": path,
                    "signedURL": (
                        f"https://example.supabase.co/storage/v1/object/sign/{KYC_DOCS_BUCKET}/{path}?token=abc"
                    ),
                    "expires_in": expires_in,
                }
                for path in paths
            ]
        }


class FakeStorage:
    def __init__(self) -> None:
        self.bucket = FakeStorageBucket()

    def from_(self, bucket: str) -> FakeStorageBucket:
        assert bucket == KYC_DOCS_BUCKET
        return self.bucket


class FakeRpc:
    def __init__(self, client: FakeSupabaseClient, fn: str, params: dict[str, Any]) -> None:
        self._client = client
        self._fn = fn
        self._params = params

    def execute(self) -> MagicMock:
        if self._fn == "approve_kyc_vendor":
            from tests.helpers.fake_approve_kyc_rpc import fake_approve_kyc_vendor

            return MagicMock(data=fake_approve_kyc_vendor(self._client, self._params))
        raise NotImplementedError(self._fn)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "vendors": FakeTable(),
            "kyc_records": FakeTable(),
            "audit_log": FakeTable(),
            "notification_outbox": FakeTable(),
            "user_roles": FakeTable(),
        }
        self.storage = FakeStorage()
        self.rpc_calls: list[str] = []
        self._block_vendor_role_grant = False

    def table(self, name: str) -> FakeTable:
        return self.tables[name]

    def rpc(self, fn: str, params: dict[str, Any]) -> FakeRpc:
        self.rpc_calls.append(fn)
        return FakeRpc(self, fn, params)


@pytest.fixture
def admin_kyc_app() -> Any:
    return create_app()


@pytest.fixture
def admin_kyc_client(admin_kyc_app: Any) -> Generator[TestClient, None, None]:
    with TestClient(admin_kyc_app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def fake_client(monkeypatch: pytest.MonkeyPatch) -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    service_wrapper = MagicMock()
    service_wrapper.client = client
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.routers.admin_kyc.get_supabase_client", lambda: service_wrapper)
    monkeypatch.setattr(
        "app.services.kyc.state_machine.get_supabase_service_client",
        lambda: service_wrapper,
    )
    return client


def _mock_verify(monkeypatch: pytest.MonkeyPatch, user_id: str = USER_ID) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )


def _mock_roles(monkeypatch: pytest.MonkeyPatch, roles_by_user: dict[str, frozenset[str]]) -> None:
    def fake_load(user_id: str, service_client: Any) -> frozenset[str]:
        _ = service_client
        return roles_by_user.get(user_id, frozenset())

    monkeypatch.setattr("app.core.auth._load_user_roles", fake_load)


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
    service_client.client.table.side_effect = lambda name: (
        FakeTable() if name == "audit_log" else MagicMock()
    )
    monkeypatch.setattr(
        "app.core.admin_audit.get_supabase_service_client",
        lambda: service_client,
    )
    return inserted


def _seed_pending_queue(fake: FakeSupabaseClient) -> None:
    now = datetime.now(UTC)
    fake.tables["vendors"].rows.extend(
        [
            {
                "id": VENDOR_ID,
                "owner_user_id": USER_ID,
                "slug": "acme-shop",
                "display_name": "Acme Shop",
                "status": "pending_kyc",
                "kyc_tier": None,
            },
            {
                "id": VENDOR_B_ID,
                "owner_user_id": OTHER_USER_ID,
                "slug": "beta-shop",
                "display_name": "Beta Shop",
                "status": "pending_kyc",
                "kyc_tier": None,
            },
        ]
    )
    fake.tables["kyc_records"].rows.extend(
        [
            {
                "id": KYC_OLD_ID,
                "vendor_id": VENDOR_ID,
                "tier": 1,
                "status": "submitted",
                "doc_storage_paths": [
                    f"kyc/{VENDOR_ID}/nrc-1700000000",
                    f"kyc/{VENDOR_ID}/selfie-1700000001",
                ],
                "momo_name_match": {
                    "phone": "+260971234567",
                    "operator": "mtn",
                    "resolved_name": "John Banda",
                    "legal_name": "John Banda",
                    "match_score": 0.95,
                    "matched": True,
                },
                "reviewer_notes": None,
                "reviewed_by": None,
                "reviewed_at": None,
                "decision_reason": None,
                "lifecycle_reason": None,
                "created_at": (now - timedelta(hours=90)).isoformat(),
                "updated_at": (now - timedelta(hours=80)).isoformat(),
            },
            {
                "id": KYC_NEW_ID,
                "vendor_id": VENDOR_B_ID,
                "tier": 1,
                "status": "submitted",
                "doc_storage_paths": [
                    f"kyc/{VENDOR_B_ID}/nrc-1700000000",
                    f"kyc/{VENDOR_B_ID}/selfie-1700000001",
                ],
                "momo_name_match": {
                    "phone": "+260971234568",
                    "operator": "airtel",
                    "resolved_name": "Jane Phiri",
                    "legal_name": "Jane Phiri",
                    "match_score": 0.91,
                    "matched": True,
                },
                "reviewer_notes": None,
                "reviewed_by": None,
                "reviewed_at": None,
                "decision_reason": None,
                "lifecycle_reason": None,
                "created_at": (now - timedelta(hours=3)).isoformat(),
                "updated_at": (now - timedelta(hours=2)).isoformat(),
            },
        ]
    )


def _seed_single_pending(fake: FakeSupabaseClient, *, kyc_id: str = KYC_NEW_ID) -> None:
    now = datetime.now(UTC)
    paths = [f"kyc/{VENDOR_B_ID}/nrc-1700000000", f"kyc/{VENDOR_B_ID}/selfie-1700000001"]
    fake.storage.bucket.objects.update(paths)
    fake.tables["vendors"].rows.append(
        {
            "id": VENDOR_B_ID,
            "owner_user_id": OTHER_USER_ID,
            "slug": "beta-shop",
            "display_name": "Beta Shop",
            "status": "pending_kyc",
            "kyc_tier": None,
        }
    )
    fake.tables["kyc_records"].rows.append(
        {
            "id": kyc_id,
            "vendor_id": VENDOR_B_ID,
            "tier": 1,
            "status": "submitted",
            "doc_storage_paths": paths,
            "momo_name_match": {
                "phone": "+260971234568",
                "operator": "airtel",
                "resolved_name": "Jane Phiri",
                "legal_name": "Jane Phiri",
                "match_score": 0.91,
                "matched": True,
            },
            "reviewer_notes": None,
            "reviewed_by": None,
            "reviewed_at": None,
            "decision_reason": None,
            "lifecycle_reason": None,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
    )


def test_sign_kyc_documents_prefers_batch_and_orders_nrc_first(
    fake_client: FakeSupabaseClient,
) -> None:
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client
    paths = ["kyc/vendor-a/selfie.jpg", "kyc/vendor-a/extra.pdf", "kyc/vendor-a/nrc.jpg"]
    documents, docs_available = sign_kyc_documents(service_wrapper, paths)
    assert docs_available is True
    assert fake_client.storage.bucket.batch_calls
    batch_paths, _expires = fake_client.storage.bucket.batch_calls[0]
    assert batch_paths[0].endswith("nrc.jpg")
    assert batch_paths[1].endswith("selfie.jpg")
    assert documents[0].doc_type == "nrc"
    assert documents[1].doc_type == "selfie"


def test_signed_url_ttl_is_at_most_five_minutes(fake_client: FakeSupabaseClient) -> None:
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client
    documents, docs_available = sign_kyc_documents(
        service_wrapper,
        ["kyc/vendor-a/nrc.jpg", "kyc/vendor-a/selfie.jpg"],
    )
    assert docs_available is True
    expires_values: list[int] = []
    if fake_client.storage.bucket.batch_calls:
        for batch_paths, expires_in in fake_client.storage.bucket.batch_calls:
            expires_values.append(expires_in)
            for path in batch_paths:
                assert path
    else:
        for path, expires_in in fake_client.storage.bucket.calls:
            assert path
            expires_values.append(expires_in)
    assert expires_values
    assert all(expires_in <= 300 for expires_in in expires_values)
    for doc in documents:
        assert doc.ttl_seconds <= 300
        assert doc.signed_url is not None
        assert doc.expires_at is not None


def test_signed_url_unusable_after_ttl(fake_client: FakeSupabaseClient) -> None:
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client
    frozen_now = datetime(2026, 7, 9, 12, 0, 0, tzinfo=UTC)
    documents, _ = sign_kyc_documents(
        service_wrapper,
        ["kyc/vendor-a/nrc.jpg"],
        now=frozen_now,
    )
    doc = documents[0]
    assert doc.expires_at == frozen_now + timedelta(seconds=SIGNED_URL_TTL_SECONDS)
    assert doc.expires_at < frozen_now + timedelta(seconds=301)
    expired_at = doc.expires_at + timedelta(seconds=1)
    assert expired_at > frozen_now + timedelta(seconds=SIGNED_URL_TTL_SECONDS)


def test_queue_ordering_oldest_first_and_sla_badge(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_pending_queue(fake_client)

    response = admin_kyc_client.get(
        "/admin/kyc",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert payload[0]["id"] == KYC_OLD_ID
    assert payload[1]["id"] == KYC_NEW_ID
    assert payload[0]["sla_badge"] == "overdue"
    assert payload[1]["sla_badge"] == "on_track"


def test_compute_sla_badge_thresholds() -> None:
    now = datetime(2026, 7, 9, 12, 0, 0, tzinfo=UTC)
    on_track, _ = compute_sla_badge(now - timedelta(hours=12), now=now)
    due_soon, _ = compute_sla_badge(now - timedelta(hours=48), now=now)
    overdue, _ = compute_sla_badge(now - timedelta(hours=96), now=now)
    assert on_track == "on_track"
    assert due_soon == "due_soon"
    assert overdue == "overdue"


ALL_CHECKS = {
    "nrc_legible": True,
    "name_matches": True,
    "selfie_matches": True,
    "not_expired": True,
}


def test_approve_transitions_vendor_active_and_enqueues_notification(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    audit_inserts = _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/approve",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reviewer_notes": "Looks good", "checklist": ALL_CHECKS},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["vendor_status"] == "active"
    assert body["kyc_record_status"] == "approved"
    assert body["notification_enqueued"] is True

    vendor = next(row for row in fake_client.tables["vendors"].rows if row["id"] == VENDOR_B_ID)
    assert vendor["status"] == "active"
    assert vendor["kyc_tier"] == 1
    kyc_row = next(row for row in fake_client.tables["kyc_records"].rows if row["id"] == KYC_NEW_ID)
    assert kyc_row["status"] == "approved"
    assert kyc_row["reviewed_by"] == USER_ID
    assert kyc_row["reviewed_at"] is not None
    assert kyc_row["decision_reason"] == "Looks good"
    outbox = fake_client.tables["notification_outbox"].rows
    assert len(outbox) == 1
    assert outbox[0]["template"] == "kyc_approved"
    assert outbox[0]["dedupe_key"] == f"kyc_approved:{KYC_NEW_ID}:whatsapp"
    audit_actions = [row["action"] for row in fake_client.tables["audit_log"].rows]
    assert "kyc.approve" in audit_actions
    assert any(
        (row.get("after") or {}).get("review_checklist") == ALL_CHECKS
        for row in [*fake_client.tables["audit_log"].rows, *audit_inserts]
    )


@pytest.mark.parametrize("failure", [False, True], ids=["missing-object", "storage-failure"])
def test_approve_fails_closed_when_document_evidence_is_unavailable(
    failure: bool,
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_single_pending(fake_client)
    if failure:
        fake_client.storage.bucket.failure = RuntimeError("storage unavailable")
    else:
        fake_client.storage.bucket.objects.remove(f"kyc/{VENDOR_B_ID}/selfie-1700000001")

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/approve",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reviewer_notes": "Looks good", "checklist": ALL_CHECKS},
    )
    assert response.status_code == (503 if failure else 422), response.text
    assert response.json()["error"]["code"] == (
        "kyc_storage_unavailable" if failure else "kyc_document_missing"
    )
    assert fake_client.rpc_calls == []
    assert fake_client.tables["vendors"].rows[0]["status"] == "pending_kyc"
    assert fake_client.tables["kyc_records"].rows[0]["status"] == "submitted"
    assert fake_client.tables["audit_log"].rows == []
    assert fake_client.tables["notification_outbox"].rows == []


def test_reject_enqueues_notification(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/reject",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reason_template": "blurry_document", "free_text": "NRC unreadable"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["kyc_record_status"] == "rejected"
    assert body["notification_enqueued"] is True
    outbox = fake_client.tables["notification_outbox"].rows
    assert outbox[0]["template"] == "kyc_rejected"


def test_request_resubmit_enqueues_notification(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/request-resubmit",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "reason_template": "incomplete_submission",
            "free_text": "Please re-upload selfie",
            "docs_requested": ["selfie"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["kyc_record_status"] == "rejected"
    assert body["notification_enqueued"] is True
    outbox = fake_client.tables["notification_outbox"].rows
    assert outbox[0]["template"] == "kyc_resubmit_requested"


def test_kyc_detail_returns_signed_documents(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_pending_queue(fake_client)

    response = admin_kyc_client.get(
        f"/admin/kyc/{KYC_OLD_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["docs_available"] is True
    assert len(body["documents"]) == 2
    doc_types = {doc["doc_type"] for doc in body["documents"]}
    assert doc_types == {"nrc", "selfie"}
    assert all(doc["signed_url"] for doc in body["documents"])
    assert all(doc["ttl_seconds"] <= 300 for doc in body["documents"])


def test_kyc_detail_refuses_to_sign_foreign_document_path(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_single_pending(fake_client)
    fake_client.tables["kyc_records"].rows[0]["doc_storage_paths"][0] = (
        f"kyc/{VENDOR_ID}/nrc-1700000000"
    )

    response = admin_kyc_client.get(
        f"/admin/kyc/{KYC_NEW_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "kyc_documents_invalid"
    assert fake_client.storage.bucket.calls == []


def test_kyc_detail_shows_incomplete_record_without_documents(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_single_pending(fake_client)
    fake_client.tables["kyc_records"].rows[0]["doc_storage_paths"] = []

    response = admin_kyc_client.get(
        f"/admin/kyc/{KYC_NEW_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["documents"] == []
    assert response.json()["docs_available"] is False


def test_kyc_detail_unknown_id_is_404_when_postgrest_returns_none(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    """postgrest's maybe_single() returns None (not an empty response) on no match."""
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_single_pending(fake_client)
    original_execute = FakeQuery.execute

    def execute(self: FakeQuery) -> Any:
        result = original_execute(self)
        if self._maybe_single and result.data is None:
            return None
        return result

    monkeypatch.setattr(FakeQuery, "execute", execute)

    response = admin_kyc_client.get(
        "/admin/kyc/99999999-9999-9999-9999-999999999999",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"


def test_non_admin_gets_403(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch, OTHER_USER_ID)
    _mock_roles(monkeypatch, {OTHER_USER_ID: frozenset({"customer"})})
    _seed_single_pending(fake_client)

    response = admin_kyc_client.get(
        "/admin/kyc",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "missing", ["nrc_legible", "name_matches", "selfie_matches", "not_expired"]
)
def test_approve_refused_when_any_checklist_item_unticked(
    missing: str,
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_single_pending(fake_client)

    for checklist in ({**ALL_CHECKS, missing: False}, None):
        body: dict[str, object] = {"reviewer_notes": "Looks good"}
        if checklist is not None:
            body["checklist"] = checklist
        response = admin_kyc_client.post(
            f"/admin/kyc/{KYC_NEW_ID}/approve",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json=body,
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "kyc_checklist_incomplete"
    kyc_row = next(row for row in fake_client.tables["kyc_records"].rows if row["id"] == KYC_NEW_ID)
    assert kyc_row["status"] != "approved"


@pytest.mark.parametrize("role", ["moderator", "rbac_vendor_ops"])
def test_only_full_admin_can_approve(
    role: str,
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    """A role that may work the review queue still cannot approve a shop."""
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({role})})
    monkeypatch.setattr(
        "app.core.auth.load_admin_permissions",
        lambda user, service_client: frozenset({"vendors.manage"}),
    )
    monkeypatch.setattr(
        "app.core.auth.load_custom_role_permissions",
        lambda user, service_client: frozenset({"vendors.manage"}),
    )
    _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/approve",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reviewer_notes": "Looks good", "checklist": ALL_CHECKS},
    )

    assert response.status_code == 403, response.text
    kyc_row = next(row for row in fake_client.tables["kyc_records"].rows if row["id"] == KYC_NEW_ID)
    assert kyc_row["status"] != "approved"
    vendor = next(row for row in fake_client.tables["vendors"].rows if row["id"] == VENDOR_B_ID)
    assert vendor["status"] != "active"
    assert fake_client.tables["notification_outbox"].rows == []


def test_superadmin_can_approve(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"superadmin"})})
    _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/approve",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reviewer_notes": "Looks good", "checklist": ALL_CHECKS},
    )
    assert response.status_code == 200, response.text


def test_opening_id_photos_is_recorded(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    audit_inserts = _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)

    response = admin_kyc_client.get(
        f"/admin/kyc/{KYC_NEW_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert len(audit_inserts) == 1
    row = audit_inserts[0]
    assert (row["action"], row["actor"], row["entity_id"]) == (
        "admin.kyc.view_documents",
        USER_ID,
        KYC_NEW_ID,
    )
    assert row["after"] == {"vendor_id": VENDOR_B_ID, "document_types": ["nrc", "selfie"]}


def test_id_photos_are_not_signed_when_the_record_cannot_be_saved(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _seed_single_pending(fake_client)
    broken = MagicMock()
    broken.client.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[])
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: broken)

    response = admin_kyc_client.get(
        f"/admin/kyc/{KYC_NEW_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "audit_write_failed"
    assert fake_client.storage.bucket.calls == []


@pytest.mark.parametrize("branch_status", ["draft", "pending_review", "rejected"])
def test_added_branch_cannot_go_live_through_the_id_check(
    branch_status: str,
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    """An owner's extra branch has its own review; the ID check must not skip it."""
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)
    vendor = next(row for row in fake_client.tables["vendors"].rows if row["id"] == VENDOR_B_ID)
    vendor.update(is_primary_branch=False, branch_status=branch_status)

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/approve",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reviewer_notes": "Looks good", "checklist": ALL_CHECKS},
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "branch_review_required"
    assert vendor["status"] != "active"

    fake_client.tables["kyc_records"].rows.clear()
    wrapper = MagicMock()
    wrapper.client = fake_client
    with pytest.raises(AppError) as refused:
        transition_submit(
            actor_id=USER_ID,
            vendor_id=VENDOR_B_ID,
            tier=1,
            doc_storage_paths=[],
            momo_name_match=None,
            service_client=wrapper,
        )
    assert refused.value.code == "branch_review_required"
    assert fake_client.tables["kyc_records"].rows == []


def test_reviewed_branch_can_still_have_its_id_check_approved(
    admin_kyc_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_single_pending(fake_client)
    vendor = next(row for row in fake_client.tables["vendors"].rows if row["id"] == VENDOR_B_ID)
    vendor.update(is_primary_branch=False, branch_status="approved")

    response = admin_kyc_client.post(
        f"/admin/kyc/{KYC_NEW_ID}/approve",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"reviewer_notes": "Looks good", "checklist": ALL_CHECKS},
    )
    assert response.status_code == 200, response.text
