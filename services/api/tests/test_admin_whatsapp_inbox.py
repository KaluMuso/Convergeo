from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers.admin_whatsapp_inbox import (
    list_whatsapp_inbox,
    mark_whatsapp_inbox_handled,
)
from fastapi.testclient import TestClient

_ADMIN = CurrentUser(id="admin-1", roles=frozenset({"admin"}), token="t")
_MESSAGE_ID = "11111111-1111-4111-8111-111111111111"


def _client(rows: list[dict[str, Any]], *, inbound_on: bool = True) -> MagicMock:
    query = MagicMock()
    for name in ("select", "eq", "order", "limit", "range", "update", "maybe_single"):
        getattr(query, name).return_value = query
    query.execute.return_value = MagicMock(data=rows)
    query.maybe_single.return_value = query
    service = MagicMock()
    service.client.table.return_value = query
    service.client.inbound_on = inbound_on
    service.query = query
    return service


def _row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": _MESSAGE_ID,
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


@pytest.fixture(autouse=True)
def _inbound_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.routers.admin_whatsapp_inbox.inbound_enabled",
        lambda client: getattr(client, "inbound_on", True),
    )


def test_lists_open_messages_with_masked_phone() -> None:
    service = _client([_row()])

    recorder = MagicMock()
    out = list_whatsapp_inbox(service, _ADMIN, recorder, status="open", limit=50, offset=0)

    service.client.table.assert_called_with("whatsapp_inbound_messages")
    service.query.eq.assert_called_with("status", "open")
    service.query.order.assert_called_once_with("received_at", desc=True)
    service.query.range.assert_called_once_with(0, 50)
    assert out.inbox_enabled is True
    assert len(out.items) == 1
    assert out.items[0].from_phone_masked == "****4567"
    assert "971234567" not in out.items[0].from_phone_masked
    assert "260" not in out.items[0].from_phone_masked
    assert out.items[0].body == "Where is my order?"
    recorder.record.assert_called_once()
    kwargs = recorder.record.call_args.kwargs
    assert kwargs["action"] == "admin.whatsapp_inbox.view"
    assert kwargs["after"]["message_ids"] == [out.items[0].id]
    assert "260971234567" not in str(kwargs)


def test_status_filter_and_empty_result() -> None:
    service = _client([])

    out = list_whatsapp_inbox(service, _ADMIN, MagicMock(), status="resolved", limit=10, offset=0)

    assert out.items == []
    assert out.has_more is False
    service.query.eq.assert_called_with("status", "resolved")
    service.query.range.assert_called_once_with(0, 10)


def test_unusable_rows_are_skipped_and_short_phone_fully_masked() -> None:
    service = _client([_row(from_phone="123"), "not-a-row"])  # type: ignore[list-item]

    out = list_whatsapp_inbox(service, _ADMIN, MagicMock(), status="open", limit=50, offset=0)

    assert len(out.items) == 1
    assert out.items[0].from_phone_masked == "****"


def test_inbox_off_returns_disabled_without_querying_messages() -> None:
    service = _client([], inbound_on=False)

    out = list_whatsapp_inbox(service, _ADMIN, MagicMock(), status="open", limit=50, offset=0)

    assert out.inbox_enabled is False
    assert out.items == []
    service.client.table.assert_not_called()


def test_has_more_when_extra_row_exists() -> None:
    service = _client([_row(), _row(id="22222222-2222-4222-8222-222222222222")])
    out = list_whatsapp_inbox(service, _ADMIN, MagicMock(), status="open", limit=1, offset=0)
    assert out.has_more is True
    assert len(out.items) == 1


def test_mark_handled_updates_open_message() -> None:
    service = MagicMock()
    table = MagicMock()
    select_q = MagicMock()
    for name in ("select", "eq", "maybe_single", "update"):
        getattr(select_q, name).return_value = select_q
    select_q.execute.side_effect = [
        MagicMock(data=_row()),
        MagicMock(data=[_row(status="resolved", resolved_at="2026-12-20T10:00:00+00:00")]),
    ]
    table.select.return_value = select_q
    table.update.return_value = select_q
    service.client.table.return_value = table

    recorder = MagicMock()
    out = mark_whatsapp_inbox_handled(UUID(_MESSAGE_ID), service, _ADMIN, recorder)
    assert out.status == "resolved"
    recorder.record.assert_called_once()
    audit = recorder.record.call_args.kwargs
    assert audit["action"] == "admin.whatsapp_inbox.mark_handled"
    assert audit["after"]["message_id"] == _MESSAGE_ID
    assert audit["after"]["from_phone_masked"] == "****4567"
    assert "Where is my order" not in str(audit)
    assert "260971234567" not in str(audit)


def test_mark_handled_is_safe_when_already_resolved() -> None:
    service = MagicMock()
    table = MagicMock()
    select_q = MagicMock()
    for name in ("select", "eq", "maybe_single"):
        getattr(select_q, name).return_value = select_q
    select_q.execute.return_value = MagicMock(
        data=_row(status="resolved", resolved_at="2026-12-20T10:00:00+00:00")
    )
    table.select.return_value = select_q
    service.client.table.return_value = table

    recorder = MagicMock()
    out = mark_whatsapp_inbox_handled(UUID(_MESSAGE_ID), service, _ADMIN, recorder)
    assert out.status == "resolved"
    table.update.assert_not_called()
    assert recorder.record.call_args.kwargs["after"]["already_resolved"] is True


def test_mark_handled_unknown_message_is_not_found() -> None:
    service = MagicMock()
    table = MagicMock()
    select_q = MagicMock()
    for name in ("select", "eq", "maybe_single"):
        getattr(select_q, name).return_value = select_q
    select_q.execute.return_value = MagicMock(data=None)
    table.select.return_value = select_q
    service.client.table.return_value = table

    with pytest.raises(AppError) as err:
        mark_whatsapp_inbox_handled(UUID(_MESSAGE_ID), service, _ADMIN, MagicMock())
    assert err.value.http_status == 404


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
    service = _client([_row()])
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
        list_response = TestClient(app).get("/admin/support/whatsapp-inbox")
        mark_response = TestClient(app).post(
            f"/admin/support/whatsapp-inbox/{_MESSAGE_ID}/mark-handled"
        )
    finally:
        app.dependency_overrides.clear()

    assert list_response.status_code == 403
    assert mark_response.status_code == 403
    service.client.table.assert_not_called()