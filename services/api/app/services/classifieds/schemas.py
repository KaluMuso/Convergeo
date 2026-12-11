"""Strict Pydantic models per classified listing sub-type."""

from __future__ import annotations

from typing import Annotated, Literal, Union

from app.schemas.base import NgweeInt, StrictModel
from pydantic import Field, model_validator

ListingKind = Literal["property", "rental", "vehicle", "land_commercial"]

PUBLIC_LISTING_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "seller_handle",
        "listing_kind",
        "status",
        "title",
        "description",
        "price_ngwee",
        "province",
        "district",
        "landmark",
        "lat",
        "lng",
        "details",
        "published_at",
        "expires_at",
        "created_at",
        "updated_at",
    }
)


class PropertyDetails(StrictModel):
    bedrooms: int = Field(ge=0, le=50)
    bathrooms: int = Field(ge=0, le=50)
    area_sqm: int | None = Field(default=None, ge=0)
    property_type: Literal["house", "flat", "townhouse", "other"]


class RentalDetails(StrictModel):
    bedrooms: int = Field(ge=0, le=50)
    bathrooms: int = Field(ge=0, le=50)
    furnished: bool = False
    billing_period: Literal["month"] = "month"


class VehicleDetails(StrictModel):
    make: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=60)
    year: int = Field(ge=1950, le=2100)
    mileage_km: int | None = Field(default=None, ge=0)
    transmission: Literal["manual", "automatic", "other"]
    fuel: Literal["petrol", "diesel", "hybrid", "electric", "other"]
    logbook_held: bool


class LandCommercialDetails(StrictModel):
    area_sqm: int | None = Field(default=None, ge=0)
    hectares: float | None = Field(default=None, ge=0)
    zoning: str | None = Field(default=None, max_length=80)
    commercial: bool = False




class ClassifiedListingWriteBase(StrictModel):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=8000)
    price_ngwee: NgweeInt
    province: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)
    landmark: str | None = Field(default=None, max_length=200)
    lat: float | None = None
    lng: float | None = None
    seller_phone_e164: str = Field(pattern=r"^\+[1-9]\d{7,14}$")


class ClassifiedPropertyWrite(ClassifiedListingWriteBase):
    listing_kind: Literal["property"] = "property"
    details: PropertyDetails


class ClassifiedRentalWrite(ClassifiedListingWriteBase):
    listing_kind: Literal["rental"] = "rental"
    details: RentalDetails


class ClassifiedVehicleWrite(ClassifiedListingWriteBase):
    listing_kind: Literal["vehicle"] = "vehicle"
    details: VehicleDetails

    @model_validator(mode="after")
    def logbook_must_be_bool(self) -> ClassifiedVehicleWrite:
        return self


class ClassifiedLandCommercialWrite(ClassifiedListingWriteBase):
    listing_kind: Literal["land_commercial"] = "land_commercial"
    details: LandCommercialDetails


ClassifiedListingWrite = Annotated[
    Union[
        ClassifiedPropertyWrite,
        ClassifiedRentalWrite,
        ClassifiedVehicleWrite,
        ClassifiedLandCommercialWrite,
    ],
    Field(discriminator="listing_kind"),
]