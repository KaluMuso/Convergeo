"""CARD_PAYMENTS_ENABLED: card-only switch. Unset = as before; clearly false hides card and
refuses NEW card sessions; Mobile Money, COD and card payments already started are untouched."""

from __future__ import annotations

import json
import uuid

import pytest
from app.routers.checkout_group import online_methods
from app.routers.checkout_payment import _validate_payment_method, available_payment_methods
from app.routers.payments_card import verify_card_payment_return
from app.services.payments.gate import (
    CARD_PAYMENTS_ENABLED_ENV,
    PAYMENTS_ALLOW_PRODUCTION_ENV,
    PAYMENTS_ENABLED_ENV,
    CardPaymentsDisabledError,
    card_payments_enabled,
    log_card_switch_state_once,
    payments_enabled,
)
from app.services.payments.lenco.config import LENCO_ENV_ENV
from tests.test_payment_state import CHECKOUT_GROUP_ID, CUSTOMER_ID, FakeServiceClient
from tests.test_payments_card import (
    VALID_TOKEN,
    _client_with_service,
    _mock_strategy,
    _seed_card_payment,
)
from tests.test_payments_card import card_service as card_service  # fixture re-used


@pytest.fixture(autouse=True)
def _gate_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PAYMENTS_ENABLED_ENV, "true")
    monkeypatch.setenv(LENCO_ENV_ENV, "sandbox")
    monkeypatch.delenv(PAYMENTS_ALLOW_PRODUCTION_ENV, raising=False)
    monkeypatch.delenv(CARD_PAYMENTS_ENABLED_ENV, raising=False)


def _card(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv(CARD_PAYMENTS_ENABLED_ENV, raising=False)
    else:
        monkeypatch.setenv(CARD_PAYMENTS_ENABLED_ENV, value)


# --- the switch ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [None, "", " ", "true", "1", "yes", "on", "TRUE", " true ", '"true"', "'on'", '" 1 "'],
)
def test_card_stays_on_when_unset_empty_or_clearly_true(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    _card(monkeypatch, value)
    assert card_payments_enabled() is True


@pytest.mark.parametrize(
    "value",
    [
        "false",
        "0",
        "no",
        "off",
        "FALSE",
        " False ",
        '"false"',
        "'false'",
        '" off "',
        "false # card hidden",
        "disabled",
        "maybe",
        "fals",
        '"',
        '""',
        "'",
        "nope",
    ],
)
def test_card_off_for_every_other_value_quoted_spaced_or_odd(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    _card(monkeypatch, value)
    assert card_payments_enabled() is False
    assert payments_enabled() is True  # Mobile Money gate unaffected


def test_card_switch_never_opens_what_the_main_gate_keeps_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(PAYMENTS_ENABLED_ENV)
    _card(monkeypatch, "true")
    assert card_payments_enabled() is False


# --- the start-up line ---------------------------------------------------------------


@pytest.mark.parametrize(("value", "state"), [(None, "on"), ('"false"', "off"), ("true", "on")])
def test_start_up_logs_whether_card_is_on_or_off_and_never_the_raw_value(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, value: str | None, state: str
) -> None:
    import app.services.payments.gate as gate

    monkeypatch.setattr(gate, "_card_state_logged", False)
    _card(monkeypatch, value)
    with caplog.at_level("INFO", logger=gate.logger.name):
        log_card_switch_state_once()
        log_card_switch_state_once()  # once only
    from app.logging import JsonFormatter

    lines = [r for r in caplog.records if r.getMessage().startswith("card_payments_switch")]
    assert len(lines) == 1
    formatted = json.loads(JsonFormatter().format(lines[0]))
    assert formatted["message"] == f"card_payments_switch {state}"
    assert value is None or value not in json.dumps(formatted)


# --- offered methods -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, ["momo", "card", "cod"]),
        ("true", ["momo", "card", "cod"]),
        ("false", ["momo", "cod"]),
    ],
)
def test_offered_methods(
    monkeypatch: pytest.MonkeyPatch, value: str | None, expected: list[str]
) -> None:
    _card(monkeypatch, value)
    assert available_payment_methods(cod_eligible=True) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, ["momo", "card"]), ("true", ["momo", "card"]), ("false", ["momo"])],
)
def test_group_page_methods(
    monkeypatch: pytest.MonkeyPatch, value: str | None, expected: list[str]
) -> None:
    _card(monkeypatch, value)
    assert online_methods(online_open=True) == expected
    assert online_methods(online_open=False) == []


# --- choosing a method ----------------------------------------------------------------


def _choose(method: str) -> tuple[object, object]:
    return _validate_payment_method(
        method=method,  # type: ignore[arg-type]
        rail="mtn" if method == "momo" else None,
        payer_number="+260961234567" if method == "momo" else None,
        total_ngwee=10_000,
        cod_cap_ngwee=50_000,
    )


@pytest.mark.parametrize("value", [None, "true", "false"])
def test_momo_and_cod_unchanged_in_all_three_states(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    _card(monkeypatch, value)
    assert _choose("momo")[0] == "mtn"
    assert _choose("cod") == (None, None)


@pytest.mark.parametrize("value", [None, "true"])
def test_choosing_card_works_when_not_switched_off(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    _card(monkeypatch, value)
    assert _choose("card") == (None, None)


def test_choosing_card_is_refused_cleanly_when_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _card(monkeypatch, "false")
    with pytest.raises(CardPaymentsDisabledError) as caught:
        _choose("card")
    assert caught.value.code == "card_payments_disabled"
    assert caught.value.http_status == 503


# --- NEW card sessions ----------------------------------------------------------------


def _new_session(service: FakeServiceClient) -> tuple[int, dict[str, object]]:
    from unittest.mock import patch

    client = _client_with_service(service)
    with patch("app.routers.payments_card.lookup_user_email", return_value="b@example.com"):
        response = client.post(
            "/payments/card/session",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"checkout_group_id": CHECKOUT_GROUP_ID},
        )
    return response.status_code, response.json()


@pytest.mark.parametrize("value", [None, "true"])
def test_new_card_session_still_works_when_not_switched_off(
    monkeypatch: pytest.MonkeyPatch,
    card_service: FakeServiceClient,
    value: str | None,
) -> None:
    _card(monkeypatch, value)
    status, _body = _new_session(card_service)
    assert status == 200


def test_new_card_session_is_refused_when_off_and_no_payment_row_is_made(
    monkeypatch: pytest.MonkeyPatch,
    card_service: FakeServiceClient,
) -> None:
    _card(monkeypatch, "false")
    status, body = _new_session(card_service)
    assert status == 503
    assert body["error"]["code"] == "card_payments_disabled"  # type: ignore[index]
    assert card_service.client.tables["payments"].rows == []


# --- a card payment already started still finishes ------------------------------------


@pytest.mark.asyncio
async def test_started_card_payment_still_verifies_and_settles_while_off(
    monkeypatch: pytest.MonkeyPatch,
    card_service: FakeServiceClient,
) -> None:
    payment_id = str(uuid.uuid4())
    _seed_card_payment(card_service.client, payment_id=payment_id)
    _card(monkeypatch, "false")
    result = await verify_card_payment_return(
        card_service,
        payment_id=payment_id,
        customer_id=CUSTOMER_ID,
        client_status="success",
        strategy=_mock_strategy(lenco_status="successful"),
    )
    assert result.verified is True
    assert result.order_confirmed is True
    assert card_service.client.tables["payments"].rows[0]["status"] == "success"
