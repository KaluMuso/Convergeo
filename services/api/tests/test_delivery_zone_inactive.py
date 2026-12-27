"""A delivery zone that is not active, or has no readable fee, means no delivery there.

Picked areas, typed landmarks, the quote and the order all follow this rule.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.routers import comparison, orders_create
from app.routers.checkout import (
    FALLBACK_DELIVERY_ZONE_KEY,
    AreaZoneInactiveError,
    area_zone,
    compute_group_delivery_fee_ngwee,
    load_zone_fees,
    resolve_address_zone,
)
from app.services.logistics.area_pricing import Area, areas_named_in_text
from app.services.logistics.delivery_pricing import base_group_fee
from app.services.orders.fulfilment import StoredChoice
from tests.test_checkout_fallback_delivery_zone import (  # noqa: F401  (fixture)
    VENDOR_ID,
    ZONES,
    _service,
    post_fulfilment,
)

# Woodlands and Kabulonga are in Band A, which is switched off here.
WITHOUT_A = {key: zone for key, zone in ZONES.items() if key != "lusaka_a"}


def _areas_service(zone_key: str | None, *, active: bool = True) -> MagicMock:
    service = MagicMock()
    chain = service.client.table.return_value.select.return_value.eq.return_value
    chain.maybe_single.return_value.execute.return_value = MagicMock(
        data={"zone_key": zone_key, "active": active} if zone_key else None
    )
    return service


# In the areas table but not in the checkout's own keyword list.
RIDGEWAY = Area(slug="ridgeway", name="Ridgeway", zone_key="lusaka_a", lat=-15.43, lng=28.31)


@pytest.mark.parametrize("fee", [None, "3000", 30.5, True])
def test_a_zone_without_a_readable_fee_is_left_out(fee: Any) -> None:
    fees = load_zone_fees({"lusaka_a": {"zone_key": "lusaka_a", "fee_ngwee": fee}})
    assert fees == {}
    with pytest.raises(AppError) as exc:
        base_group_fee("v", "lusaka_a", fees)
    assert exc.value.code == "checkout.outside_delivery_zone"
    assert exc.value.http_status == 422
    with pytest.raises(AppError):
        compute_group_delivery_fee_ngwee(subtotal_ngwee=10_000, zone_key="lusaka_a", zone_fees=fees)


def test_a_fee_of_zero_typed_on_purpose_still_counts() -> None:
    fees = load_zone_fees({"lusaka_a": {"fee_ngwee": 0}})
    assert base_group_fee("v", "lusaka_a", fees) == 0
    assert base_group_fee("v", None, fees) == 0


def test_a_landmark_in_an_inactive_zone_is_collection_only() -> None:
    service = _service({FALLBACK_DELIVERY_ZONE_KEY: "lusaka_b"})
    for place in (
        {"lat": None, "lng": None, "landmark": "Woodlands Stage 2"},
        {"lat": -15.4167, "lng": 28.2833, "landmark": None},
    ):
        assert resolve_address_zone(service, ZONES, **place) == "lusaka_a"
        assert resolve_address_zone(service, WITHOUT_A, **place) is None


def test_a_picked_area_in_an_inactive_zone_is_collection_only() -> None:
    assert area_zone(_areas_service("lusaka_a"), ZONES, "woodlands") == "lusaka_a"
    assert area_zone(_areas_service(None), ZONES, "nowhere") is None
    with pytest.raises(AreaZoneInactiveError):
        area_zone(_areas_service("lusaka_a"), WITHOUT_A, "woodlands")


def test_an_area_switched_off_together_with_its_zone_is_collection_only() -> None:
    off = _areas_service("lusaka_a", active=False)
    with pytest.raises(AreaZoneInactiveError):
        area_zone(off, WITHOUT_A, "woodlands")
    # Only the area is off: the landmark still decides, as before.
    assert area_zone(off, ZONES, "woodlands") is None


def test_a_landmark_naming_a_listed_area_in_an_inactive_zone_is_collection_only() -> None:
    service = _service({FALLBACK_DELIVERY_ZONE_KEY: "lusaka_b"})
    place: dict[str, Any] = {"lat": None, "lng": None, "landmark": "Ridgeway, near the clinic"}
    with patch("app.routers.checkout.load_areas", return_value={"ridgeway": RIDGEWAY}) as load:
        assert resolve_address_zone(service, WITHOUT_A, **place) is None
        load.assert_called_once_with(service.client, include_inactive=True)
        # Unchanged while every zone is on, and for a landmark nobody can place.
        assert resolve_address_zone(service, ZONES, **place) == "lusaka_b"
        place["landmark"] = "behind the blue gate"
        assert resolve_address_zone(service, WITHOUT_A, **place) == "lusaka_b"
    with patch("app.routers.checkout.load_areas", side_effect=RuntimeError("down")):
        # Whether the address is in the closed zone can't be known, so no delivery.
        assert resolve_address_zone(service, WITHOUT_A, **place) is None
        assert resolve_address_zone(service, ALL_ZONES, **place) == "lusaka_b"


ALL_ZONES = {**ZONES, "lusaka_c": {"zone_key": "lusaka_c", "fee_ngwee": 6_500}}
AREAS = {
    slug: Area(slug=slug, name=name, zone_key=zone, lat=-15.4, lng=28.3, aliases=aliases)
    for slug, name, zone, aliases in (
        ("munali", "Munali", "lusaka_b", ()),
        ("kaunda_square", "Kaunda Square", "lusaka_b", ()),
        ("garden", "Garden Compound", "lusaka_b", ("garden compound",)),
        ("linda", "Linda", "lusaka_b", ("linda compound",)),
        ("ngwerere", "Ngwerere", "lusaka_c", ()),
        ("kamwala", "Kamwala", "lusaka_b", ()),
        ("kamwala_south", "Kamwala South", "lusaka_a", ()),
    )
}


@pytest.mark.parametrize(
    ("off", "fallback", "landmark", "expected"),
    [
        # A nearer place named beside the address never opens the closed zone.
        ("lusaka_b", "lusaka_a", "Munali, near UNZA", None),
        ("lusaka_b", "lusaka_a", "Kaunda Square Stage 2, off Great East Road past Arcades", None),
        ("lusaka_b", "lusaka_a", "Garden Compound, near Emmasdale", None),
        ("lusaka_c", "lusaka_a", "Ngwerere, past Chelstone", None),
        ("lusaka_c", "lusaka_a", "Kaunda Square, Ngwerere Rd", None),
        ("lusaka_b", "lusaka_a", "Linda", None),
        ("lusaka_b", "lusaka_a", "Linda near Kabwata", None),
        ("lusaka_b", "lusaka_a", "Garden, near Emmasdale", None),
        # A closed zone nearer than the place found changes nothing: the farthest wins.
        ("lusaka_b", "lusaka_a", "Chalala, past Munali", "lusaka_c"),
        ("lusaka_b", "lusaka_a", "Plot 5 Linda, near Kabwata", None),
        ("lusaka_b", "lusaka_a", "Linda (near Kabwata)", None),
        # Ordinary words count too while that zone is closed: the buyer picks the area.
        ("lusaka_b", "lusaka_a", "Woodlands, garden gate", None),
        ("lusaka_c", "lusaka_a", "Woodlands, garden gate", "lusaka_a"),
        # A name that is only part of a longer one.
        ("lusaka_b", "lusaka_a", "Kamwala South", None),
    ],
)
def test_every_area_named_beside_the_address_is_looked_at(
    off: str, fallback: str, landmark: str, expected: str | None
) -> None:
    service = _service({FALLBACK_DELIVERY_ZONE_KEY: fallback})
    zones = {key: zone for key, zone in ALL_ZONES.items() if key != off}
    place: dict[str, Any] = {"lat": None, "lng": None, "landmark": landmark}
    with patch("app.routers.checkout.load_areas", return_value=AREAS):
        assert resolve_address_zone(service, zones, **place) == expected
        with_all = resolve_address_zone(service, ALL_ZONES, **place)
    with patch("app.routers.checkout.load_areas", return_value={}):
        assert resolve_address_zone(service, ALL_ZONES, **place) == with_all


def test_half_a_gps_position_is_read_by_landmark_and_checked_too() -> None:
    zones = {key: zone for key, zone in ALL_ZONES.items() if key != "lusaka_b"}
    with patch("app.routers.checkout.load_areas", return_value=AREAS):
        zone = resolve_address_zone(
            _service({}), zones, lat=-15.4, lng=None, landmark="Linda, near Kabwata"
        )
    assert zone is None


def test_a_longer_area_name_hides_the_shorter_one_inside_it() -> None:
    named = areas_named_in_text("Kamwala South, near Munali", AREAS.values())
    assert {area.slug for area in named} == {"kamwala_south", "munali"}


@pytest.mark.parametrize(
    "address",
    [
        {"landmark": "Woodlands Stage 2"},
        # The picked area is in the inactive zone; the landmark names an active one.
        {"landmark": "Matero market", "area_slug": "woodlands"},
        # Named in the areas table only.
        {"landmark": "Ridgeway, near the clinic"},
    ],
)
def test_checkout_refuses_delivery_to_an_inactive_zone(
    post_fulfilment: Any,  # noqa: F811
    address: dict[str, Any],
) -> None:
    area = MagicMock(spec=Area, zone_key="lusaka_a")
    with (
        patch.dict(ZONES, clear=True, values=WITHOUT_A),
        patch("app.routers.checkout._load_areas_safely", return_value={"woodlands": area}),
        patch("app.routers.checkout.load_areas", return_value={"ridgeway": RIDGEWAY}),
    ):
        response, service = post_fulfilment({FALLBACK_DELIVERY_ZONE_KEY: "lusaka_b"}, address)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "checkout.outside_delivery_zone"
    assert service.group_updates == []


@pytest.mark.parametrize("slug", ["woodlands", None])
def test_an_order_is_refused_when_its_zone_was_switched_off_after_the_quote(
    slug: str | None,
) -> None:
    service = _areas_service("lusaka_a")
    address = {"landmark": "Woodlands Stage 2", "area_slug": slug}
    with (
        patch.object(orders_create, "_load_delivery_zones", return_value=WITHOUT_A),
        patch.object(orders_create, "_load_own_address", return_value=address),
        patch.object(orders_create, "price_checkout_delivery", return_value={}),
        patch.object(orders_create, "authoritative_vendor_groups") as build,
    ):
        orders_create._authoritative_groups(
            service,
            customer_id=str(uuid.uuid4()),
            address_id=str(uuid.uuid4()),
            cart_lines=[],
            stored_choices={
                VENDOR_ID: StoredChoice(
                    vendor_id=VENDOR_ID, fulfilment="delivery", delivery_zone="lusaka_a"
                )
            },
            declared=[],
        )
    # No zone for a delivered group: authoritative_vendor_groups refuses the order.
    assert build.call_args.kwargs["address_zone"] is None


def test_the_comparison_shows_no_delivery_price_for_an_inactive_zone() -> None:
    listing = MagicMock(delivery_available=True)
    with patch.object(comparison, "_load_delivery_zones", return_value={}):
        assert comparison._attach_comparison_delivery_fees(MagicMock(), [listing]) == [listing]
    listing.model_copy.assert_not_called()
