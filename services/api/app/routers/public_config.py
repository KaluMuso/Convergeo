"""Public, read-only platform config surfaces (no auth, cacheable).

Routes (auto-discovered via the module-level ``router``):

* ``GET /public/config/commission-rates`` — D4 category commission percentages for
  marketing/checkout display. Service-role read of ``commission_rates``; safe to
  cache at the edge (``s-maxage=300``).
* ``GET /public/config/storefront`` — read-only storefront display thresholds from
  ``platform_config`` (free-delivery threshold, low-stock threshold) so the web UI
  never re-hard-codes values the API enforces.
* ``GET /public/config/areas`` — Lusaka delivery areas for the address picker.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Protocol

from app.deps import get_supabase_client
from app.routers.checkout_payment import DEFAULT_COD_CAP_NGEWEE
from app.schemas.base import StrictModel
from app.services import busy_mode
from app.services.coupons.store import (
    BIRTHDAY_FLAG,
    COUPONS_FLAG,
    GIFT_ORDERS_FLAG,
    flag_enabled,
)
from app.services.logistics.delivery_pricing import DEFAULT_AUTO_FREE_THRESHOLD_NGWEE
from app.services.pilot_gate import (
    SERVICES_BOOK_NOW_FLAG,
    SERVICES_DIRECT_QUOTES_FLAG,
    SERVICES_FREE_REQUESTS_FLAG,
    events_live,
    service_way_open,
    services_live,
)
from app.services.pilot_hide import pilot_hide_public_config
from app.services.pilot_limits import load_pilot_limits
from fastapi import APIRouter, Depends, Response
from pydantic import Field

router = APIRouter(prefix="/public/config", tags=["public-config"])

PUBLIC_COMMISSION_CACHE_CONTROL = "public, s-maxage=300, stale-while-revalidate=60"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class PublicCommissionRate(StrictModel):
    category_key: str
    rate_pct: int | float = Field(description="Percentage from rate_bps (no float drift)")


class PublicCommissionRatesResponse(StrictModel):
    rates: list[PublicCommissionRate]
    updated_at: datetime


def _bps_to_rate_pct(rate_bps: int) -> int | float:
    if rate_bps % 100 == 0:
        return rate_bps // 100
    return float(Decimal(rate_bps) / Decimal(100))


def _parse_updated_at(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


@router.get("/commission-rates", response_model=PublicCommissionRatesResponse)
def get_public_commission_rates(
    response: Response,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PublicCommissionRatesResponse:
    db_response = (
        service_client.client.table("commission_rates")
        .select("category_key, rate_bps, updated_at")
        .order("category_key")
        .execute()
    )
    rows = db_response.data if isinstance(db_response.data, list) else []

    rates: list[PublicCommissionRate] = []
    latest_updated_at: datetime | None = None

    for row in rows:
        if not isinstance(row, dict):
            continue
        category_key = row.get("category_key")
        rate_bps = row.get("rate_bps")
        if not isinstance(category_key, str) or not isinstance(rate_bps, int):
            continue

        rates.append(
            PublicCommissionRate(
                category_key=category_key,
                rate_pct=_bps_to_rate_pct(rate_bps),
            )
        )

        row_updated_at = _parse_updated_at(row.get("updated_at"))
        if row_updated_at is not None and (
            latest_updated_at is None or row_updated_at > latest_updated_at
        ):
            latest_updated_at = row_updated_at

    response.headers["Cache-Control"] = PUBLIC_COMMISSION_CACHE_CONTROL

    return PublicCommissionRatesResponse(
        rates=rates,
        updated_at=latest_updated_at or datetime.now(UTC),
    )


PUBLIC_STOREFRONT_CACHE_CONTROL = "public, s-maxage=60, stale-while-revalidate=60"
FREE_DELIVERY_THRESHOLD_KEY = "free_delivery_threshold_ngwee"
AUTO_FREE_DELIVERY_THRESHOLD_KEY = "auto_free_delivery_threshold_ngwee"
LOW_STOCK_THRESHOLD_KEY = "low_stock_threshold"
COD_CAP_KEY = "cod_cap_ngwee"
PRODUCT_QUESTIONS_FLAG = "product_questions"
# Mirrors the default used by the low-stock n8n job (internal_n8n.py).
DEFAULT_LOW_STOCK_THRESHOLD = 5


class PublicStorefrontConfigResponse(StrictModel):
    free_delivery_threshold_ngwee: int = Field(ge=0)
    #: Retail basket at/above which delivery is free automatically (< 500 kg).
    auto_free_delivery_threshold_ngwee: int = Field(ge=0)
    low_stock_threshold: int = Field(ge=0)
    #: Growth features (default OFF). The API enforces each flag again on every call.
    coupons_enabled: bool = False
    gift_orders_enabled: bool = False
    birthday_greetings_enabled: bool = False
    # Pilot gate: services and events are "coming soon" until these flags are ON.
    services_live: bool = False
    # Ways to get a service besides posting a job; each has its own switch.
    services_book_now: bool = False
    services_free_requests: bool = False
    services_direct_quotes: bool = False
    events_live: bool = False
    #: Max checkout total (ngwee) during the pilot; ``null`` when the limit is off.
    pilot_max_order_ngwee: int | None = None
    #: Per-order cash limit (ngwee), the same number checkout enforces. Read-only; the
    #: storefront only shows it when cash can actually be chosen.
    cod_cap_ngwee: int = Field(default=DEFAULT_COD_CAP_NGEWEE, ge=0)
    #: Public product Q&A (``product_questions`` flag; fails closed).
    product_questions_enabled: bool = False


def _read_config_int(client: Any, key: str, default: int) -> int:
    response = (
        client.table("platform_config").select("value").eq("key", key).maybe_single().execute()
    )
    data = getattr(response, "data", None) if response is not None else None
    if not isinstance(data, dict):
        return default
    value = data.get("value")
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return default


@router.get("/storefront", response_model=PublicStorefrontConfigResponse)
def get_public_storefront_config(
    response: Response,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PublicStorefrontConfigResponse:
    client = service_client.client
    pilot_limits = load_pilot_limits(client)
    response.headers["Cache-Control"] = PUBLIC_STOREFRONT_CACHE_CONTROL
    return PublicStorefrontConfigResponse(
        # Per-vendor "free delivery above K200" is retired (logistics phase 1):
        # 0 tells the cart to show no per-vendor free-delivery progress.
        free_delivery_threshold_ngwee=0,
        auto_free_delivery_threshold_ngwee=_read_config_int(
            client, AUTO_FREE_DELIVERY_THRESHOLD_KEY, DEFAULT_AUTO_FREE_THRESHOLD_NGWEE
        ),
        low_stock_threshold=_read_config_int(
            client, LOW_STOCK_THRESHOLD_KEY, DEFAULT_LOW_STOCK_THRESHOLD
        ),
        coupons_enabled=flag_enabled(service_client, COUPONS_FLAG),
        gift_orders_enabled=flag_enabled(service_client, GIFT_ORDERS_FLAG),
        birthday_greetings_enabled=flag_enabled(service_client, BIRTHDAY_FLAG),
        services_live=services_live(service_client),
        services_book_now=service_way_open(service_client, SERVICES_BOOK_NOW_FLAG),
        services_free_requests=service_way_open(service_client, SERVICES_FREE_REQUESTS_FLAG),
        services_direct_quotes=service_way_open(service_client, SERVICES_DIRECT_QUOTES_FLAG),
        events_live=events_live(service_client),
        pilot_max_order_ngwee=pilot_limits.max_order_ngwee,
        cod_cap_ngwee=_read_config_int(client, COD_CAP_KEY, DEFAULT_COD_CAP_NGEWEE),
        product_questions_enabled=flag_enabled(service_client, PRODUCT_QUESTIONS_FLAG),
    )


PUBLIC_AREAS_CACHE_CONTROL = "public, s-maxage=3600, stale-while-revalidate=600"


class PublicArea(StrictModel):
    slug: str
    name: str
    aliases: list[str] = Field(default_factory=list)


class PublicAreasResponse(StrictModel):
    areas: list[PublicArea]


@router.get("/areas", response_model=PublicAreasResponse)
def get_public_areas(
    response: Response,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PublicAreasResponse:
    """Lusaka delivery areas for the address-form picker (names only, no prices)."""
    rows = (
        service_client.client.table("areas")
        .select("slug, name, aliases")
        .eq("active", True)
        .order("name")
        .execute()
    ).data
    areas = [
        PublicArea(
            slug=str(row["slug"]),
            name=str(row["name"]),
            aliases=[a for a in row.get("aliases") or [] if isinstance(a, str)],
        )
        for row in (rows if isinstance(rows, list) else [])
        if isinstance(row, dict) and isinstance(row.get("slug"), str) and row.get("name")
    ]
    response.headers["Cache-Control"] = PUBLIC_AREAS_CACHE_CONTROL
    return PublicAreasResponse(areas=areas)


PUBLIC_BUSY_MODE_CACHE_CONTROL = "public, s-maxage=30, stale-while-revalidate=30"


class PublicBusyModeResponse(StrictModel):
    level: int = Field(ge=busy_mode.MIN_LEVEL, le=busy_mode.MAX_LEVEL)
    #: Customer-app features to hide at this level (see ``busy_mode.Feature``).
    paused_features: list[str]


PUBLIC_PILOT_HIDE_CACHE_CONTROL = "public, s-maxage=60, stale-while-revalidate=60"


class PublicPilotHideResponse(StrictModel):
    wishlist: bool = True
    vendor_imports: bool = True
    business_buyers: bool = True
    vendor_collections: bool = True
    vendor_bulk_price: bool = True
    ads_flash_deals: bool = True
    ask_vergeo: bool = True


@router.get("/pilot-hide", response_model=PublicPilotHideResponse)
def get_public_pilot_hide(
    response: Response,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PublicPilotHideResponse:
    """Booleans for customer/vendor UI to hide non-pilot surfaces.

    Fail-open on the server when a row is missing.
    """
    response.headers["Cache-Control"] = PUBLIC_PILOT_HIDE_CACHE_CONTROL
    return PublicPilotHideResponse(**pilot_hide_public_config(service_client))


@router.get("/busy-mode", response_model=PublicBusyModeResponse)
def get_public_busy_mode(
    response: Response,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PublicBusyModeResponse:
    level = busy_mode.get_level(service_client)
    response.headers["Cache-Control"] = PUBLIC_BUSY_MODE_CACHE_CONTROL
    return PublicBusyModeResponse(level=level, paused_features=busy_mode.paused_features(level))
