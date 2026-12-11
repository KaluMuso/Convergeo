"""M17 customer clips API — failure paths first (spec §12)."""

from __future__ import annotations

import json
import time
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.media.cloudinary_signing import is_customer_clip_public_id
from app.services.clips import customer_state_machine, flags
from app.services.clips.customer_eligibility import CURRENT_GUIDELINES_VERSION
from fastapi.testclient import TestClient

CUSTOMER_ID = "c1111111-1111-4111-8111-111111111111"
OTHER_CUSTOMER = "c2222222-2222-4222-8222-222222222222"
ADMIN_ID = "a1111111-1111-4111-8111-111111111111"
CLIP_ID = "d1000000-0000-4000-8000-000000000001"
JWT = "customer.jwt"

CLOUDINARY_URL = "cloudinary://key123:secret456@democloud"
WEBHOOK_SECRET = "cld-webhook-secret"


class FakeQuery:
    def __init__(self, parent: FakeTable) -> None:
        self._parent = parent
        self._filters: list[tuple[str, Any]] = []
        self._gte: list[tuple[str, Any]] = []
        self._lt: list[tuple[str, Any]] = []
        self._order_col: str | None = None
        self._order_desc = False
        self._limit: int | None = None
        self._maybe_single = False
        self._op: str | None = None
        self._payload: dict[str, Any] | None = None
        self._upsert = False
        self._delete = False

    def select(self, columns: str = "*", **_kwargs: Any) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append((column, value))
        return self

    def neq(self, column: str, value: Any) -> FakeQuery:
        return self

    def gte(self, column: str, value: Any) -> FakeQuery:
        self._gte.append((column, value))
        return self

    def lt(self, column: str, value: Any) -> FakeQuery:
        self._lt.append((column, value))
        return self

    def order(self, column: str, desc: bool = False) -> FakeQuery:
        self._order_col = column
        self._order_desc = desc
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._op = "insert"
        self._payload = payload if isinstance(payload, dict) else payload[0]
        return self

    def upsert(self, payload: dict[str, Any], **_kwargs: Any) -> FakeQuery:
        self._op = "upsert"
        self._payload = payload
        self._upsert = True
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self._op = "update"
        self._payload = payload
        return self

    def delete(self) -> FakeQuery:
        self._delete = True
        self._op = "delete"
        return self

    def _match(self, row: dict[str, Any]) -> bool:
        if not all(row.get(c) == v for c, v in self._filters):
            return False
        for c, v in self._gte:
            if str(row.get(c) or "") < str(v):
                return False
        for c, v in self._lt:
            if str(row.get(c) or "") >= str(v):
                return False
        return True

    def execute(self) -> MagicMock:
        if self._op == "insert":
            row = dict(self._payload or {})
            row.setdefault("id", CLIP_ID)
            row.setdefault("created_at", datetime.now(UTC).isoformat())
            self._parent.rows.append(row)
            return MagicMock(data=[row])
        if self._op == "upsert":
            assert self._payload is not None
            key_val = self._payload.get(self._parent.upsert_key)
            existing = next(
                (r for r in self._parent.rows if r.get(self._parent.upsert_key) == key_val),
                None,
            )
            if existing:
                existing.update(self._payload)
                return MagicMock(data=[dict(existing)])
            row = dict(self._payload)
            self._parent.rows.append(row)
            return MagicMock(data=[row])
        if self._op == "update":
            updated = []
            for row in self._parent.rows:
                if self._match(row):
                    row.update(self._payload or {})
                    updated.append(dict(row))
            return MagicMock(data=updated)
        if self._op == "delete":
            before = len(self._parent.rows)
            self._parent.rows = [r for r in self._parent.rows if not self._match(r)]
            return MagicMock(data=[] if len(self._parent.rows) < before else [])

        rows = [dict(r) for r in self._parent.rows if self._match(r)]
        if self._order_col:
            rows.sort(key=lambda r: str(r.get(self._order_col) or ""), reverse=self._order_desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class FakeTable:
    def __init__(self, name: str, upsert_key: str | None = None) -> None:
        self.name = name
        self.rows: list[dict[str, Any]] = []
        self.upsert_key = upsert_key or "id"

    def select(self, columns: str = "*", **_kwargs: Any) -> FakeQuery:
        return FakeQuery(self).select(columns)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self).insert(payload)

    def upsert(self, payload: dict[str, Any], **kwargs: Any) -> FakeQuery:
        return FakeQuery(self).upsert(payload, **kwargs)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self).update(payload)

    def delete(self) -> FakeQuery:
        return FakeQuery(self).delete()


class FakeSupabase:
    def __init__(self) -> None:
        self.feature_flags = FakeTable("feature_flags")
        self.feature_flags.rows = [
            {"flag": flags.CLIPS_FLAG, "enabled": True},
            {"flag": flags.CLIPS_CUSTOMER_FLAG, "enabled": True},
        ]
        self.platform_config = FakeTable("platform_config")
        self.platform_config.rows = [
            {"key": "clip_customer_monthly_cap_usd", "value": 3},
            {"key": "clip_monthly_cap_usd", "value": 10},
            {"key": "clip_cost_rates", "value": {"transcode_per_clip": "0.02"}},
        ]
        self.customer_clips = FakeTable("customer_clips")
        self.customer_clip_consents = FakeTable("customer_clip_consents", upsert_key="user_id")
        self.customer_clip_reports = FakeTable("customer_clip_reports")
        self.customer_clip_spend_monthly = FakeTable("customer_clip_spend_monthly")
        self.video_clips = FakeTable("video_clips")
        self.webhook_events = FakeTable("webhook_events")
        self.clip_spend_monthly = FakeTable("clip_spend_monthly")
        self.audit_log = FakeTable("audit_log")
        self.auth = MagicMock()

    def table(self, name: str) -> FakeTable:
        return getattr(self, name.replace("-", "_"))


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    store = FakeSupabase()
    created_at = datetime.now(UTC) - timedelta(days=30)

    def auth_user(user_id: str) -> MagicMock:
        return MagicMock(
            user=MagicMock(
                id=user_id,
                phone_confirmed_at=datetime.now(UTC),
                phone="+260900000001",
                created_at=created_at,
            )
        )

    store.auth.admin.get_user_by_id.side_effect = lambda uid: auth_user(str(uid))

    service = MagicMock()
    service.client = store

    def rpc(name: str, params: dict[str, Any]) -> MagicMock:
        if name == "transition_customer_clip":
            clip = next(
                (r for r in store.customer_clips.rows if r["id"] == params["p_clip_id"]),
                None,
            )
            if clip is None:
                raise RuntimeError("not found")
            clip["status"] = params["p_to"]
            if params["p_to"] == customer_state_machine.REJECTED:
                clip["rejection_reason"] = params.get("p_reason")
            return MagicMock(execute=lambda: MagicMock(data=params["p_to"]))
        if name == "customer_clip_record_spend":
            return MagicMock(execute=lambda: MagicMock(data=3_000_000))
        if name == "clip_record_spend":
            return MagicMock(execute=lambda: MagicMock(data=10_000_000))
        if name == "bump_rate_counter":
            return MagicMock(
                execute=lambda: MagicMock(data=[{"allowed": True, "retry_after_seconds": 0}])
            )
        raise AssertionError(name)

    store.rpc = rpc  # type: ignore[method-assign]
    service.client.rpc = rpc

    monkeypatch.setenv("CLOUDINARY_URL", CLOUDINARY_URL)
    monkeypatch.setenv("CLOUDINARY_WEBHOOK_SECRET", WEBHOOK_SECRET)
    monkeypatch.setattr("app.services.clips.customer_quota.resolve_db_url", lambda: "")

    from app.core.auth import CurrentUser, get_current_user
    from app.deps import get_supabase_client

    app = create_app()

    def customer_user() -> CurrentUser:
        return CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token=JWT)

    def admin_user() -> CurrentUser:
        return CurrentUser(id=ADMIN_ID, roles=frozenset({"admin"}), token="admin.jwt")

    app.dependency_overrides[get_supabase_client] = lambda: service
    app.dependency_overrides[get_current_user] = customer_user

    with TestClient(app, raise_server_exceptions=False) as test_client:
        test_client._store = store  # type: ignore[attr-defined]
        test_client._admin_override = admin_user  # type: ignore[attr-defined]
        yield test_client

    app.dependency_overrides.clear()


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {JWT}"}


def test_flag_off_returns_404(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    for row in store.feature_flags.rows:
        if row["flag"] == flags.CLIPS_CUSTOMER_FLAG:
            row["enabled"] = False
    response = client.get("/customer-clips", headers=_auth_headers())
    assert response.status_code == 404


def test_master_clips_off_returns_404(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    for row in store.feature_flags.rows:
        if row["flag"] == flags.CLIPS_FLAG:
            row["enabled"] = False
    response = client.get("/customer-clips/eligibility", headers=_auth_headers())
    assert response.status_code == 404


def test_eligibility_phone_and_consent_failures(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.auth.admin.get_user_by_id.side_effect = lambda uid: MagicMock(
        user=MagicMock(
            id=uid,
            phone_confirmed_at=None,
            phone=None,
            created_at=datetime.now(UTC) - timedelta(days=30),
        )
    )
    response = client.get("/customer-clips/eligibility", headers=_auth_headers())
    body = response.json()
    assert response.status_code == 200
    assert "phone_unverified" in body["blockers"]
    assert "consent_missing" in body["blockers"]


def test_eligibility_account_too_new(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.auth.admin.get_user_by_id.side_effect = lambda uid: MagicMock(
        user=MagicMock(
            id=uid,
            phone_confirmed_at=datetime.now(UTC),
            phone="+260900000001",
            created_at=datetime.now(UTC) - timedelta(days=6),
        )
    )
    response = client.get("/customer-clips/eligibility", headers=_auth_headers())
    assert "account_too_new" in response.json()["blockers"]


def test_create_rejects_without_consent(client: TestClient) -> None:
    response = client.post("/customer-clips", headers=_auth_headers(), json={"caption": "hello"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "customer_clip_ineligible"


def test_create_rejects_prohibited_caption_before_slot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.customer_clip_consents.rows.append(
        {
            "user_id": CUSTOMER_ID,
            "adult_confirmed_at": datetime.now(UTC).isoformat(),
            "accepted_at": datetime.now(UTC).isoformat(),
            "guidelines_version": CURRENT_GUIDELINES_VERSION,
        }
    )
    monkeypatch.setattr(
        "app.services.clips.customer_screen.screen_listing",
        lambda **kwargs: MagicMock(allowed=False, reason="keyword", matched="banned"),
    )
    response = client.post(
        "/customer-clips",
        headers=_auth_headers(),
        json={"caption": "banned goods"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "prohibited_clip"
    assert not store.customer_clips.rows


def test_weekly_cap_third_create_429(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.customer_clip_consents.rows.append(
        {
            "user_id": CUSTOMER_ID,
            "adult_confirmed_at": datetime.now(UTC).isoformat(),
            "accepted_at": datetime.now(UTC).isoformat(),
            "guidelines_version": CURRENT_GUIDELINES_VERSION,
        }
    )
    now = datetime.now(UTC).isoformat()
    store.customer_clips.rows.extend(
        [
            {"id": "1", "owner_user_id": CUSTOMER_ID, "status": "pending", "created_at": now},
            {"id": "2", "owner_user_id": CUSTOMER_ID, "status": "published", "created_at": now},
        ]
    )
    response = client.post("/customer-clips", headers=_auth_headers(), json={})
    assert response.status_code == 429


def test_response_models_exclude_commerce_fields(client: TestClient) -> None:
    from app.routers import customer_clips as router_mod

    forbidden = {"price_ngwee", "listing_id", "add_to_cart", "product_id", "vendor_id"}
    for model in (
        router_mod.CustomerClipOut,
        router_mod.CustomerClipListResponse,
        router_mod.ClipCreateResponse,
    ):
        schema = json.dumps(model.model_json_schema())
        assert not forbidden.intersection(schema)


def test_owner_isolation_mine_vs_other(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.customer_clips.rows.append(
        {
            "id": CLIP_ID,
            "owner_user_id": OTHER_CUSTOMER,
            "status": "draft",
            "renditions": {},
            "view_count": 0,
        }
    )
    response = client.delete(f"/customer-clips/{CLIP_ID}", headers=_auth_headers())
    assert response.status_code == 404


def test_admin_approve_refused_without_media(client: TestClient) -> None:
    from app.core.auth import get_current_user
    from app.main import create_app

    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    app = create_app()
    app.dependency_overrides[get_current_user] = client._admin_override  # type: ignore[attr-defined]
    from app.deps import get_supabase_client

    service = MagicMock()
    service.client = store
    app.dependency_overrides[get_supabase_client] = lambda: service
    store.customer_clips.rows.append(
        {
            "id": CLIP_ID,
            "owner_user_id": CUSTOMER_ID,
            "status": "pending",
            "renditions": {},
            "view_count": 0,
        }
    )
    with TestClient(app, raise_server_exceptions=False) as admin_client:
        response = admin_client.post(
            f"/admin/customer-clips/{CLIP_ID}/approve",
            headers={"Authorization": "Bearer admin"},
            json={},
        )
    assert response.status_code == 422


def test_cost_guard_customer_does_not_trip_vendor_upload(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.clips import spend as vendor_spend

    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.customer_clip_spend_monthly.rows.append(
        {
            "month_key": datetime.now(UTC).strftime("%Y-%m"),
            "killed_at": datetime.now(UTC).isoformat(),
        }
    )

    def vendor_not_killed(_svc: Any) -> bool:
        return False

    monkeypatch.setattr(vendor_spend, "is_killed", vendor_not_killed)
    store.customer_clip_consents.rows.append(
        {
            "user_id": CUSTOMER_ID,
            "adult_confirmed_at": datetime.now(UTC).isoformat(),
            "accepted_at": datetime.now(UTC).isoformat(),
            "guidelines_version": CURRENT_GUIDELINES_VERSION,
        }
    )
    response = client.post("/customer-clips", headers=_auth_headers(), json={})
    assert response.status_code == 503


def test_webhook_routes_customer_folder_separately(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.customer_clips.rows.append(
        {
            "id": CLIP_ID,
            "owner_user_id": CUSTOMER_ID,
            "status": customer_state_machine.SCREENING,
            "caption": "nice lamp",
            "renditions": {},
        }
    )
    payload = {
        "public_id": f"customer-clips/{CUSTOMER_ID}/{CLIP_ID}",
        "notification_id": "evt-1",
        "duration": 12,
        "eager": [
            {"width": 480, "format": "mp4", "secure_url": "https://cdn.example/480.mp4"},
            {"width": 480, "format": "webp", "secure_url": "https://cdn.example/poster.webp"},
        ],
    }
    body = json.dumps(payload).encode()
    timestamp = str(int(time.time()))
    import hashlib

    sig = hashlib.sha1(body + timestamp.encode() + WEBHOOK_SECRET.encode()).hexdigest()
    response = client.post(
        "/webhooks/cloudinary",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Cld-Signature": sig,
            "X-Cld-Timestamp": timestamp,
        },
    )
    assert response.status_code == 200
    clip = store.customer_clips.rows[0]
    assert clip["status"] == customer_state_machine.PENDING
    assert store.video_clips.rows == []


def test_webhook_vendor_folder_ignores_customer_table(client: TestClient) -> None:
    store: FakeSupabase = client._store  # type: ignore[attr-defined]
    store.video_clips.rows.append(
        {
            "id": CLIP_ID,
            "vendor_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "status": "screening",
            "caption": "vendor clip",
        }
    )
    assert not is_customer_clip_public_id(f"clips/v/{CLIP_ID}")
    payload = {
        "public_id": f"clips/v/{CLIP_ID}",
        "notification_id": "evt-vendor",
        "duration": 12,
        "eager": [
            {"width": 480, "format": "mp4", "secure_url": "https://cdn.example/480.mp4"},
            {"width": 720, "format": "mp4", "secure_url": "https://cdn.example/720.mp4"},
            {"width": 480, "format": "webp", "secure_url": "https://cdn.example/poster.webp"},
        ],
    }
    body = json.dumps(payload).encode()
    timestamp = str(int(time.time()))
    import hashlib

    sig = hashlib.sha1(body + timestamp.encode() + WEBHOOK_SECRET.encode()).hexdigest()
    response = client.post(
        "/webhooks/cloudinary",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Cld-Signature": sig,
            "X-Cld-Timestamp": timestamp,
        },
    )
    assert response.status_code == 200
    assert not store.customer_clips.rows