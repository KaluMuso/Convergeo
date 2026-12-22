from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser
from app.routers.admin_whatsapp_inbox import list_whatsapp_inbox
from fastapi.testclient import TestClient

_ADMIN = CurrentUser(id="admin-1", roles=frozenset({"admin"}), token="t")


def _client(rows: list[dict[str, Any]]) -> MagicMock:
    query = MagicMock()
    for name in ("select", "eq", "order", "limit"):
        getattr(query, name).return_value = query
    query.execute.return_value = MagicMock(data=rows)
    service = MagicMock()
    service.client.table.return_value = query
    service.query = query
    return service


def _row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "11111111-1111-4111-8111-111111111111",
        "from_phone": "260971234567",
        "profile_id": None,
        "message_type": "text",
        "body": "Where is my order?",
        "intent": "other",
        "status": "open",
        "received_at": "2026-12-19T20:00:00+00:00",
        "auto_replied_at": None,
        "resolved_at": None,
    }
    row.update(overrides)
    return row


def test_lists_open_messages_with_masked_phone() -> None:
    service = _client([_row()])

    recorder = MagicMock()
    out = list_whatsapp_inbox(service, _ADMIN, recorder, status="open", limit=50)

    service.client.table.assert_called_once_with("whatsapp_inbound_messages")
    service.query.eq.assert_called_once_with("status", "open")
    service.query.order.assert_called_once_with("received_at", desc=True)
    service.query.limit.assert_called_once_with(50)
    assert len(out) == 1
    assert out[0].from_phone_masked == "****4567"
    assert "971234567" not in out[0].from_phone_masked
    assert "260" not in out[0].from_phone_masked
    assert out[0].body == "Where is my order?"
    recorder.record.assert_called_once()
    kwargs = recorder.record.call_args.kwargs
    assert kwargs["action"] == "admin.whatsapp_inbox.view"
    assert kwargs["after"]["message_ids"] == [out[0].id]
    assert "260971234567" not in str(kwargs)


def test_status_filter_and_empty_result() -> None:
    service = _client([])

    assert list_whatsapp_inbox(service, _ADMIN, MagicMock(), status="resolved", limit=10) == []

    service.query.eq.assert_called_once_with("status", "resolved")
    service.query.limit.assert_called_once_with(10)


def test_unusable_rows_are_skipped_and_short_phone_fully_masked() -> None:
    service = _client([_row(from_phone="123"), "not-a-row"])  # type: ignore[list-item]

    out = list_whatsapp_inbox(service, _ADMIN, MagicMock(), status="open", limit=50)

    assert len(out) == 1
    assert out[0].from_phone_masked == "****"


@pytest.mark.parametrize(
    "roles",
    [
        frozenset({"moderator"}),
        frozenset({"rbac_support"}),
        frozenset({"rbac_support", "moderator"}),
        frozenset({"customer"}),
    ],
)
def test_only_full_admins_reach_the_inbox_over_http(
    roles: frozenset[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.auth import get_current_user
    from app.deps import get_supabase_client
    from app.main import create_app

    service = _client([_row()])
    # An rbac role that holds support.manage must still be refused: the route has no
    # permission-map entry, so only admin / superadmin pass.
    rbac = MagicMock()
    rbac.client.table.return_value.select.return_value.in_.return_value.execute.return_value = (
        MagicMock(data=[{"permissions": ["support.manage"]}])
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id="u1", roles=roles, token="t"
    )
    app.dependency_overrides[get_supabase_client] = lambda: service
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: rbac)
    try:
        response = TestClient(app).get("/admin/support/whatsapp-inbox")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    service.client.table.assert_not_called()
