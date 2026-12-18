"""Starting payment for a checkout that holds tickets needs events_live (pilot gate)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.services.payments import initiate
from app.services.pilot_gate import require_events_live_for_group

GROUP = "c0000000-0000-4000-8000-000000000001"


def _service(*, tickets: bool, live: bool) -> Any:
    client = MagicMock()

    def table(name: str) -> MagicMock:
        t = MagicMock()
        if name == "checkout_ticket_holds":
            t.select.return_value.eq.return_value.limit.return_value.execute.return_value = (
                MagicMock(data=[{"id": "h1"}] if tickets else [])
            )
        else:  # feature_flags
            t.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
                MagicMock(data={"enabled": live})
            )
        return t

    client.table.side_effect = table
    return SimpleNamespace(client=client)


def test_group_with_tickets_refused_while_events_off() -> None:
    with pytest.raises(AppError) as exc:
        require_events_live_for_group(_service(tickets=True, live=False), GROUP)
    assert exc.value.code == "pilot.coming_soon"
    assert exc.value.http_status == 403


def test_group_with_tickets_allowed_when_events_on() -> None:
    require_events_live_for_group(_service(tickets=True, live=True), GROUP)


def test_group_without_tickets_unaffected_by_flag() -> None:
    require_events_live_for_group(_service(tickets=False, live=False), GROUP)


def test_claim_payment_attempt_refuses_ticket_group_before_rpc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = _service(tickets=True, live=False)
    with pytest.raises(AppError) as exc:
        initiate.claim_payment_attempt(
            service,
            checkout_group_id=GROUP,
            actor_id=GROUP,
            payment_id="p",
            rail="mtn",
            reference="r",
            raw={},
        )
    assert exc.value.code == "pilot.coming_soon"
    service.client.rpc.assert_not_called()


def test_resume_of_inflight_payment_is_not_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = _service(tickets=True, live=False)
    service.client.rpc.side_effect = RuntimeError("reached rpc")
    with pytest.raises(RuntimeError, match="reached rpc"):
        initiate.claim_payment_attempt(
            service,
            checkout_group_id=GROUP,
            actor_id=GROUP,
            payment_id="p",
            rail="mtn",
            reference="r",
            raw={},
            resume=True,
        )
