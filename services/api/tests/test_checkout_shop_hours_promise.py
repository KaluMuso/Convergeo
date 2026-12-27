"""When the shop hours leave no delivery day the fulfilment step promises none.

The shop confirms the day; the fee, the order and the checkout itself are unchanged.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from contextlib import ExitStack
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.checkout import PickupLocationOut
from fastapi.testclient import TestClient

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
LISTING_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ZONES: dict[str, dict[str, Any]] = {
    "lusaka_a": {"zone_key": "lusaka_a", "label": "Band A", "fee_ngwee": 3000},
    "lusaka_b": {"zone_key": "lusaka_b", "label": "Band B", "fee_ngwee": 4500},
}


def _service(config: dict[str, Any]) -> MagicMock:
    service = MagicMock()
    updates: list[dict[str, Any]] = []
    service.group_updates = updates

    def table(name: str) -> MagicMock:
        builder = MagicMock()
        if name == "platform_config":

            def by_key(_column: str, key: str) -> MagicMock:
                chain = MagicMock()
                row = {"value": config[key]} if key in config else None
                chain.maybe_single.return_value.execute.return_value = MagicMock(data=row)
                return chain

            builder.select.return_value.eq.side_effect = by_key
        elif name == "checkout_groups":

            def update(payload: dict[str, Any]) -> MagicMock:
                updates.append(payload)
                return MagicMock()

            builder.update.side_effect = update
        return builder

    service.client.table.side_effect = table
    return service


def _location(days: list[str]) -> PickupLocationOut:
    return PickupLocationOut(
        landmark="Cairo Road", lat=-15.4, lng=28.3, hours={day: "09:00-17:00" for day in days}
    )


@pytest.fixture
def post_fulfilment() -> Generator[Any, None, None]:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=CUSTOMER_ID, roles=frozenset({"customer"}), token="tok"
    )
    item = {"id": str(uuid.uuid4()), "listing_id": LISTING_ID, "qty": 1, "unit_price_ngwee": 10_000}
    listing = {"id": LISTING_ID, "vendor_id": VENDOR_ID, "title_override": "Chitenge"}

    def call(locations: Any) -> Any:
        service = _service({})
        app.dependency_overrides[get_supabase_client] = lambda: service
        pending = ({"id": "s", "status": "pending"}, datetime.now(UTC))
        with ExitStack() as stack:
            for target, value in (
                ("_ensure_session_active", pending),
                ("get_user_client", MagicMock()),
                ("_fetch_active_cart_by_user", {"id": str(uuid.uuid4())}),
                ("_fetch_cart_items", [item]),
                ("fetch_listings_for_items", {LISTING_ID: listing}),
                ("_load_free_delivery_threshold", 20_000),
                ("_load_delivery_zones", ZONES),
            ):
                stack.enter_context(patch(f"app.routers.checkout.{target}", return_value=value))
            if isinstance(locations, Exception):
                # The pickup lookup works; only the delivering-shops hours read fails.
                stack.enter_context(
                    patch(
                        "app.routers.checkout._fetch_vendor_locations",
                        side_effect=[{}, locations],
                    )
                )
            else:
                stack.enter_context(
                    patch("app.routers.checkout._fetch_vendor_locations", return_value=locations)
                )
            return TestClient(app, raise_server_exceptions=False).post(
                "/checkout/steps/fulfilment",
                json={
                    "session_id": str(uuid.uuid4()),
                    "address": {"landmark": "Woodlands Stage 2"},
                    "groups": [{"vendor_id": VENDOR_ID, "fulfilment": "delivery"}],
                },
            )

    yield call


def test_unknown_shop_hours_still_promise_an_ordinary_day(post_fulfilment: Any) -> None:
    body = post_fulfilment({}).json()
    assert body["delivery_promise"] is not None
    assert body["delivery_promise_needs_shop"] is False


def test_open_weekday_hours_still_promise_a_day(post_fulfilment: Any) -> None:
    body = post_fulfilment({VENDOR_ID: _location(["mon", "tue", "wed", "thu", "fri"])}).json()
    assert body["delivery_promise"] is not None
    assert body["delivery_promise_needs_shop"] is False


def test_a_sunday_only_shop_promises_no_day_and_the_shop_confirms(post_fulfilment: Any) -> None:
    response = post_fulfilment({VENDOR_ID: _location(["sun"])})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["delivery_promise"] is None
    assert body["delivery_promise_needs_shop"] is True
    assert body["delivery_fee_ngwee"] == 3000  # the fee never depends on shop hours


def test_a_failed_shop_hours_lookup_promises_no_day_but_checkout_goes_on(
    post_fulfilment: Any,
) -> None:
    response = post_fulfilment(RuntimeError("db down"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["delivery_promise"] is None
    assert body["delivery_promise_needs_shop"] is True
    assert body["delivery_fee_ngwee"] == 3000
