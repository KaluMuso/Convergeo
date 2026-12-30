"""Card widget phone: an account with no profile phone uses the checkout's typed contact number
(never written to the profile); profile phone still wins; with neither, the answer is unchanged."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.routers.payments_card import verify_card_payment_return
from app.services.payments.base import QueryStatusResult
from tests.test_payment_state import CHECKOUT_GROUP_ID, CUSTOMER_ID, FakeServiceClient
from tests.test_payments_card import (
    VALID_TOKEN,
    _client_with_service,
)
from tests.test_payments_card import card_service as card_service  # fixture re-used

TYPED = "+260971234567"
PROFILE_PHONE = "+260961111111"


def _profile(service: FakeServiceClient) -> dict[str, Any]:
    return service.client.tables["profiles"].rows[0]


def _group(service: FakeServiceClient) -> dict[str, Any]:
    return service.client.tables["checkout_groups"].rows[0]


def _post(service: FakeServiceClient) -> Any:
    client = _client_with_service(service)
    with patch("app.routers.payments_card.lookup_user_email", return_value="b@example.com"):
        return client.post(
            "/payments/card/session",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
            json={"checkout_group_id": CHECKOUT_GROUP_ID},
        )


def _resume(service: FakeServiceClient, payment_id: str) -> Any:
    client = _client_with_service(service)
    with patch("app.routers.payments_card.lookup_user_email", return_value="b@example.com"):
        return client.get(
            f"/payments/card/{payment_id}/session",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )


def test_new_session_uses_the_typed_contact_phone_when_the_profile_has_none(
    card_service: FakeServiceClient,
) -> None:
    _profile(card_service)["phone"] = None
    _group(card_service)["contact_phone"] = TYPED
    response = _post(card_service)
    assert response.status_code == 200
    assert response.json()["customer"]["phone"] == TYPED
    # Never written to the profile.
    assert _profile(card_service)["phone"] is None


def test_resumed_session_uses_the_typed_contact_phone_too(
    card_service: FakeServiceClient,
) -> None:
    _profile(card_service)["phone"] = ""
    _group(card_service)["contact_phone"] = TYPED
    payment_id = _post(card_service).json()["payment_id"]
    response = _resume(card_service, payment_id)
    assert response.status_code == 200
    assert response.json()["customer"]["phone"] == TYPED
    assert _profile(card_service)["phone"] == ""


def test_profile_phone_still_wins(card_service: FakeServiceClient) -> None:
    _group(card_service)["contact_phone"] = TYPED
    response = _post(card_service)
    assert response.status_code == 200
    assert response.json()["customer"]["phone"] == PROFILE_PHONE


@pytest.mark.parametrize("typed", [None, "", "not a number", "+15551234567"])
def test_neither_phone_answers_as_before_and_makes_no_payment(
    card_service: FakeServiceClient, typed: str | None
) -> None:
    _profile(card_service)["phone"] = None
    _group(card_service)["contact_phone"] = typed
    response = _post(card_service)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "checkout.profile_incomplete"
    assert response.json()["error"]["details"]["field"] == "phone"


@pytest.mark.asyncio
async def test_card_checkout_without_a_profile_phone_runs_from_session_to_paid(
    card_service: FakeServiceClient,
) -> None:
    _profile(card_service)["phone"] = None
    _group(card_service)["contact_phone"] = TYPED
    created = _post(card_service)
    assert created.status_code == 200
    payment_id = created.json()["payment_id"]
    assert uuid.UUID(payment_id)
    # Lenco reports the paid amount under the reference this very session was created with.
    strategy = MagicMock()
    strategy.query_status = AsyncMock(
        return_value=QueryStatusResult(
            reference=created.json()["reference"], status="successful", amount_major="100.00"
        )
    )
    result = await verify_card_payment_return(
        card_service,
        payment_id=payment_id,
        customer_id=CUSTOMER_ID,
        client_status="success",
        strategy=strategy,
    )
    assert result.verified is True
    assert result.order_confirmed is True
    assert card_service.client.tables["payments"].rows[0]["status"] == "success"
