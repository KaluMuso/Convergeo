"""The ``cash_on_delivery`` switch: off, missing or unreadable means no NEW cash order.

Orders already placed are untouched: replays return before the switch is read, and nothing
that handles a placed order reads it.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.routers import checkout_payment
from app.services import pilot_gate
from app.services.orders import create
from tests.test_checkout_payment import VALID_TOKEN, _client_with_service, _mock_service
from tests.test_cod_open_order_limit import _drive

_REAL_READER = pilot_gate.cash_on_delivery_on
CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
SESSION_ID = "aaaaaaaa-0000-0000-0000-000000000001"


class _Flags:
    """``feature_flags`` with one row, no row, or a table that can't be read."""

    def __init__(self, state: bool | None | Exception) -> None:
        self.state = state
        self.client = self
        self.asked: list[str] = []

    def table(self, name: str) -> _Flags:
        assert name == "feature_flags"
        return self

    def select(self, _columns: str) -> _Flags:
        return self

    def eq(self, _column: str, flag: str) -> _Flags:
        self.asked.append(flag)
        return self

    def maybe_single(self) -> _Flags:
        return self

    def execute(self) -> Any:
        if isinstance(self.state, Exception):
            raise self.state
        return SimpleNamespace(data=None if self.state is None else {"enabled": self.state})


OFF_STATES = [
    pytest.param(False, id="off"),
    pytest.param(None, id="missing"),
    pytest.param(RuntimeError("down"), id="unreadable"),
]


def _switch(monkeypatch: pytest.MonkeyPatch, state: bool | None | Exception) -> _Flags:
    flags = _Flags(state)

    def read(_service: Any) -> bool:
        return _REAL_READER(flags)

    monkeypatch.setattr(pilot_gate, "cash_on_delivery_on", read)
    monkeypatch.setattr(checkout_payment, "cash_on_delivery_on", read)
    monkeypatch.setattr(
        checkout_payment, "enforce_one_open_cod_order", lambda *_a, **_k: None, raising=True
    )
    return flags


def _service(session_id: str) -> Any:
    return _mock_service(
        session_id=session_id, subtotal=10_000, delivery_fee=0, total=10_000, phone_confirmed=True
    )


def _options(session_id: str) -> dict[str, Any]:
    response = _client_with_service(_service(session_id)).get(
        f"/checkout/steps/payment-options?session_id={session_id}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _choose(session_id: str, method: str) -> Any:
    body: dict[str, Any] = {"session_id": session_id, "method": method}
    if method == "momo":
        body.update({"rail": "mtn", "payer_number": "+260961234567"})
    return _client_with_service(_service(session_id)).post(
        "/checkout/steps/payment", headers={"Authorization": f"Bearer {VALID_TOKEN}"}, json=body
    )


@pytest.mark.parametrize("state", OFF_STATES)
def test_cash_is_not_listed_while_the_switch_is_off(
    state: bool | None | Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags = _switch(monkeypatch, state)
    body = _options(str(uuid.uuid4()))
    assert body["cod_eligible"] is False
    assert "cod" not in body["available_methods"]
    # Not a phone problem, so the buyer is not asked to confirm one.
    assert body["cod_requires_verified_phone"] is False
    assert body["cod_unavailable_reason"] == "switched_off"
    assert flags.asked == ["cash_on_delivery"]


@pytest.mark.parametrize("state", OFF_STATES)
def test_choosing_cash_is_refused_and_mobile_money_still_works(
    state: bool | None | Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    _switch(monkeypatch, state)
    refused = _choose(str(uuid.uuid4()), "cod")
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "checkout.cod_unavailable"
    paid = _choose(str(uuid.uuid4()), "momo")
    assert paid.status_code == 200, paid.text
    assert paid.json()["cod_eligible"] is False


def test_with_the_switch_on_cash_is_listed_and_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    _switch(monkeypatch, True)
    body = _options(str(uuid.uuid4()))
    assert body["cod_eligible"] is True
    assert "cod" in body["available_methods"]
    assert body["cod_unavailable_reason"] is None
    assert _choose(str(uuid.uuid4()), "cod").status_code == 200


def _blocked_by(code: str) -> Any:
    def check(*_a: Any, **_k: Any) -> None:
        raise AppError(code=code, message="", http_status=422)

    return check


@pytest.mark.parametrize(
    ("reason", "patches"),
    [
        ("tickets", {"_session_has_tickets": lambda *_a: True}),
        ("not_for_this_order", {"_is_gift_checkout": lambda *_a: True}),
        ("over_limit", {"_load_cod_cap_ngwee": lambda *_a: 9_999}),
        ("phone_not_confirmed", {"cod_phone_ok": lambda *_a, **_k: False}),
        (
            "open_cash_order",
            {"enforce_one_open_cod_order": _blocked_by("checkout.cod_open_order_limit")},
        ),
        # A check that can't be read hides cash; paying online is not affected.
        (
            "not_for_this_order",
            {"enforce_one_open_cod_order": _blocked_by("checkout.cod_check_unavailable")},
        ),
    ],
)
def test_the_reason_cash_is_not_offered(
    reason: str, patches: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _switch(monkeypatch, True)
    for name, value in patches.items():
        monkeypatch.setattr(checkout_payment, name, value)
    monkeypatch.setattr(checkout_payment, "payments_enabled", lambda: True)
    body = _options(str(uuid.uuid4()))
    assert body["cod_unavailable_reason"] == reason
    assert body["cod_eligible"] is False
    assert body["available_methods"] == ["momo", "card"]
    assert body["cod_requires_verified_phone"] is (reason == "phone_not_confirmed")


@pytest.mark.parametrize("state", OFF_STATES)
def test_order_creation_refuses_cash_again_at_confirm(
    state: bool | None | Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    _switch(monkeypatch, state)
    with pytest.raises(AppError) as exc:
        _drive(monkeypatch, "cod", lambda: None)
    assert exc.value.code == "checkout.cod_unavailable"
    assert exc.value.details["message_key"] == "checkout.payment.codUnavailable"
    assert _drive(monkeypatch, "momo", lambda: None) == []


def test_an_order_already_placed_is_returned_while_the_switch_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    flags = _switch(monkeypatch, False)
    placed = object()
    monkeypatch.setattr(
        create, "_fetch_existing_by_idempotency_key", lambda *_a, **_k: {"id": SESSION_ID}
    )
    monkeypatch.setattr(create, "_is_ordered", lambda *_a, **_k: True)
    monkeypatch.setattr(create, "_result_from_group", lambda *_a, **_k: placed)
    result = create.create_orders_atomic(
        client=object(),
        customer_id=CUSTOMER_ID,
        session_id=SESSION_ID,
        idempotency_key="k",
        payment_method="cod",
        cart_lines=[],
        vendor_groups=[],
    )
    assert result is placed
    assert flags.asked == []


def test_only_checkout_reads_the_switch_and_only_one_place_creates_cash_orders() -> None:
    """A new reader or a new way to create a cash order must be looked at on purpose."""
    app_dir = Path(create.__file__).resolve().parents[2]
    readers, creators = set(), set()
    for path in app_dir.rglob("*.py"):
        text = path.read_text()
        name = path.relative_to(app_dir).as_posix()
        if "cash_on_delivery_on" in text or "require_cash_on_delivery" in text:
            readers.add(name)
        if "INSERT INTO public.orders" in text or 'table("orders").insert' in text:
            creators.add(name)
    assert readers == {
        "services/pilot_gate.py",
        "routers/checkout_payment.py",
        "services/orders/create.py",
    }
    # Tickets and booked services are always paid online: both write cod = false.
    assert creators == {
        "services/orders/create.py",
        "services/tickets/purchase.py",
        "services/rfq/engagement.py",
    }
