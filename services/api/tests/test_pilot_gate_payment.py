"""Starting payment for a checkout that holds tickets needs events_live (pilot gate)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.services.payments import initiate
from app.services.pilot_gate import require_paid_tickets_live_for_group

GROUP = "c0000000-0000-4000-8000-000000000001"


def _service(*, tickets: bool, live: bool, direct: bool = False) -> Any:
    """``tickets`` = unified-cart hold row; ``direct`` = /tickets/checkout shape (order item)."""
    client = MagicMock()

    def table(name: str) -> MagicMock:
        t = MagicMock()
        if name == "checkout_ticket_holds":
            t.select.return_value.eq.return_value.limit.return_value.execute.return_value = (
                MagicMock(data=[{"id": "h1"}] if tickets else [])
            )
        elif name == "orders":
            t.select.return_value.eq.return_value.execute.return_value = MagicMock(
                data=[{"id": "o1"}] if direct else []
            )
        elif name == "order_items":
            chain = t.select.return_value.in_.return_value.eq.return_value.limit.return_value
            chain.execute.return_value = MagicMock(data=[{"id": "i1"}])
        else:  # feature_flags
            t.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
                MagicMock(data={"enabled": live})
            )
        return t

    client.table.side_effect = table
    return SimpleNamespace(client=client)


def test_group_with_tickets_refused_while_events_off() -> None:
    with pytest.raises(AppError) as exc:
        require_paid_tickets_live_for_group(_service(tickets=True, live=False), GROUP)
    assert exc.value.code == "pilot.coming_soon"
    assert exc.value.http_status == 403


def test_direct_ticket_checkout_group_refused_while_events_off() -> None:
    """/tickets/checkout writes order items, not hold rows (Codex P1 on #1632)."""
    with pytest.raises(AppError) as exc:
        require_paid_tickets_live_for_group(_service(tickets=False, live=False, direct=True), GROUP)
    assert exc.value.code == "pilot.coming_soon"


def test_direct_ticket_checkout_claim_refused_before_rpc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = _service(tickets=False, live=False, direct=True)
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


def test_group_with_tickets_allowed_when_events_on() -> None:
    require_paid_tickets_live_for_group(_service(tickets=True, live=True), GROUP)


def test_group_without_tickets_unaffected_by_flag() -> None:
    require_paid_tickets_live_for_group(_service(tickets=False, live=False), GROUP)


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


def _claim(service: Any, *, resume: bool) -> None:
    initiate.claim_payment_attempt(
        service,
        checkout_group_id=GROUP,
        actor_id=GROUP,
        payment_id="p",
        rail="card",
        reference="r",
        raw={},
        resume=resume,
    )


def test_resuming_an_unpaid_ticket_card_session_is_refused_while_events_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The widget would open a collection for a ticket checkout while Events is off."""
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = _service(tickets=True, live=False)
    with pytest.raises(AppError) as exc:
        _claim(service, resume=True)
    assert exc.value.code == "pilot.coming_soon"
    service.client.rpc.assert_not_called()


def test_resuming_a_direct_ticket_checkout_is_refused_while_events_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = _service(tickets=False, live=False, direct=True)
    with pytest.raises(AppError):
        _claim(service, resume=True)
    service.client.rpc.assert_not_called()


@pytest.mark.parametrize(("tickets", "live"), [(True, True), (False, False)])
def test_resume_still_works_with_events_on_and_for_product_only_checkouts(
    monkeypatch: pytest.MonkeyPatch, tickets: bool, live: bool
) -> None:
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    monkeypatch.setattr(
        initiate,
        "_enforce_pilot_limits_for_group",
        lambda *_a, **_k: pytest.fail("limits are not re-judged on resume"),
    )
    service = _service(tickets=tickets, live=live)
    service.client.rpc.side_effect = RuntimeError("reached rpc")
    with pytest.raises(RuntimeError, match="reached rpc"):
        _claim(service, resume=True)


def test_missing_events_flag_fails_closed_on_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(initiate, "require_payments_enabled", lambda **_: None)
    service = _service(tickets=True, live=False)
    with pytest.raises(AppError):
        _claim(service, resume=True)
