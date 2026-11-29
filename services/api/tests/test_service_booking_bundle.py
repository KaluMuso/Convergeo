"""POST /services/{id}/book with an offer: the quote is the bundle-allocated price.

Kept apart from test_service_booking.py, whose source hash is pinned by the
coordinator gate inputs.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from tests.test_service_booking import (
    CUSTOMER_ID,
    IDEM,
    SERVICE_ID,
    FakeClient,
    _accept_result,
    _allow_rate_limits,  # noqa: F401 - autouse fixture
    _make_client,
    _mock_spine,
)
from tests.test_service_booking import (
    fake as _fake_fixture,
)

fake = _fake_fixture  # re-exported so pytest finds the fixture here

# --------------------------------------------------------------------------- #
# Bundle booking: the quote is the bundle-allocated price
# --------------------------------------------------------------------------- #

OFFER_ID = "0ffe0000-0000-4000-8000-000000000001"


def _capture_sql(scripts: list[str]) -> Any:
    def run(script: str) -> MagicMock:
        scripts.append(script)
        return MagicMock(ok=True, error=None, rows=[])

    return run


def _bundle_price(final: int = 80_000) -> Any:
    from app.services.offers.service_bookings import ServiceBookingPrice

    return ServiceBookingPrice(
        offer_id=OFFER_ID,
        service_id=SERVICE_ID,
        list_total_ngwee=100_000,
        final_total_ngwee=final,
        snapshot={"kind": "service"},
    )


def test_book_with_offer_quotes_the_allocated_price(
    fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts: list[str] = []
    accept_mock = _mock_spine(monkeypatch, existing=None, accept=_accept_result())
    monkeypatch.setattr(
        "app.services.rfq.booking.run_sql_script",
        _capture_sql(scripts),
    )
    pricing = MagicMock(return_value=_bundle_price())
    monkeypatch.setattr("app.services.offers.service_bookings.price_service_booking", pricing)
    client = _make_client(user_id=CUSTOMER_ID, fake=fake)

    response = client.post(
        f"/services/{SERVICE_ID}/book",
        json={"idempotency_key": IDEM, "offer_id": OFFER_ID.upper()},
    )
    assert response.status_code == 200, response.text
    kwargs = pricing.call_args.kwargs
    assert kwargs["offer_id"] == OFFER_ID  # normalised
    assert kwargs["booking_price_ngwee"] == 100_000  # list price in, share out
    # The synthesized quote carries the allocated price, never the list price.
    assert "80000" in scripts[0] and "100000" not in scripts[0]
    assert accept_mock.call_args.kwargs["offer"].final_total_ngwee == 80_000


def test_book_without_offer_never_prices_a_bundle(
    fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    accept_mock = _mock_spine(monkeypatch, existing=None, accept=_accept_result())
    pricing = MagicMock()
    monkeypatch.setattr("app.services.offers.service_bookings.price_service_booking", pricing)
    client = _make_client(user_id=CUSTOMER_ID, fake=fake)
    assert (
        client.post(f"/services/{SERVICE_ID}/book", json={"idempotency_key": IDEM}).status_code
        == 200
    )
    pricing.assert_not_called()
    assert accept_mock.call_args.kwargs["offer"] is None


def test_book_with_unusable_offer_creates_nothing(
    fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.errors import AppError

    scripts: list[str] = []
    accept_mock = _mock_spine(monkeypatch, existing=None, accept=_accept_result())
    monkeypatch.setattr(
        "app.services.rfq.booking.run_sql_script",
        _capture_sql(scripts),
    )

    def incomplete(*_a: Any, **_k: Any) -> Any:
        raise AppError(code="offers.bundle_incomplete", message="x", http_status=409)

    monkeypatch.setattr("app.services.offers.service_bookings.price_service_booking", incomplete)
    client = _make_client(user_id=CUSTOMER_ID, fake=fake)
    response = client.post(
        f"/services/{SERVICE_ID}/book", json={"idempotency_key": IDEM, "offer_id": OFFER_ID}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "offers.bundle_incomplete"
    assert scripts == []
    accept_mock.assert_not_called()


def test_book_rejects_a_malformed_offer_id(fake: FakeClient) -> None:
    client = _make_client(user_id=CUSTOMER_ID, fake=fake)
    response = client.post(
        f"/services/{SERVICE_ID}/book", json={"idempotency_key": IDEM, "offer_id": "nope"}
    )
    assert response.status_code == 422
