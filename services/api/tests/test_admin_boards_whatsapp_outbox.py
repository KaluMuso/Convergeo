"""Authz and masking for the read-only WhatsApp outbox admin board (#1775)."""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.admin_boards_whatsapp_outbox import _mask_destination
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
ROW_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
TOKEN = {"Authorization": "Bearer valid.jwt.token"}
PATH = "/admin/boards/whatsapp-outbox"


class _OutboxFake:
    def __init__(self) -> None:
        self.client = MagicMock()
        self.client.table.side_effect = self._table

    def _table(self, name: str) -> MagicMock:
        assert name == "notification_outbox"
        query = MagicMock()
        for method in ("select", "eq", "order", "limit"):
            getattr(query, method).return_value = query
        query.execute.return_value = SimpleNamespace(
            data=[
                {
                    "id": ROW_ID,
                    "template": "compliance_confirmation",
                    "status": "sent",
                    "attempts": 1,
                    "next_retry_at": None,
                    "created_at": datetime(2026, 12, 20, 8, 0, tzinfo=UTC).isoformat(),
                    "payload": {"to": "+260971234567", "template": "compliance_confirmation"},
                }
            ]
        )
        return query


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, _OutboxFake], None, None]:
    fake = _OutboxFake()
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: fake)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: fake
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, fake


def _as(monkeypatch: pytest.MonkeyPatch, roles: set[str], permissions: set[str]) -> None:
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda user_id, service_client: frozenset(roles)
    )
    granted = lambda user, client: frozenset(permissions)  # noqa: E731
    monkeypatch.setattr("app.core.auth.load_admin_permissions", granted)
    monkeypatch.setattr("app.core.auth.load_custom_role_permissions", granted)


def test_mask_destination_reads_canonical_to_key() -> None:
    masked = _mask_destination({"to": "+260971234567"})
    assert masked is not None
    assert "971234567" not in (masked or "")
    assert masked == "••••4567"


@pytest.mark.parametrize("role", ["customer", "vendor"])
def test_customer_and_vendor_are_denied(
    api: tuple[TestClient, _OutboxFake], monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    client, _ = api
    _as(monkeypatch, {role}, set())
    assert client.get(PATH, headers=TOKEN).status_code == 403


def test_finance_read_only_is_denied(
    api: tuple[TestClient, _OutboxFake], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api
    _as(monkeypatch, {"rbac_finance"}, {"finance.read"})
    assert client.get(PATH, headers=TOKEN).status_code == 403


def test_anonymous_is_denied(api: tuple[TestClient, _OutboxFake]) -> None:
    client, _ = api
    assert client.get(PATH).status_code == 401


def test_support_manage_reaches_board_with_masked_destination(
    api: tuple[TestClient, _OutboxFake], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api
    _as(monkeypatch, {"rbac_support"}, {"support.manage"})
    resp = client.get(PATH, headers=TOKEN)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["destination_masked"] is not None
    assert "971234567" not in body["items"][0]["destination_masked"]