from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services import busy_mode
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# Validation bounds (API stricter than DB where noted)
# ---------------------------------------------------------------------------
MAX_RATE_BPS = 2000
MIN_RELEASE_DELIVERED_HOURS = 1
MAX_RELEASE_DELIVERED_HOURS = 168
MIN_RELEASE_SHIPPED_DAYS = 1
MAX_RELEASE_SHIPPED_DAYS = 90
MIN_RESERVATION_TTL_MIN = 1
MAX_RESERVATION_TTL_MIN = 120
MIN_AI_GUEST_QUOTA = 1
MAX_AI_GUEST_QUOTA = 100
MIN_AI_FREE_MONTHLY_QUOTA = 1
MAX_AI_FREE_MONTHLY_QUOTA = 1000
MIN_AI_MONTHLY_CAP_USD = 1
MAX_AI_MONTHLY_CAP_USD = 100
# Ask Vergeo daily quotas (per Africa/Lusaka day): key -> (min, max).
AI_DAILY_QUOTA_BOUNDS: dict[str, tuple[int, int]] = {
    "ai_guest_daily_quota": (1, 100),
    "ai_free_daily_quota": (1, 1000),
    "ai_premium_daily_quota": (1, 5000),
    # Multi-branch anti-duplication: min metres between sibling branches.
    "branch_min_sibling_distance_m": (10, 5000),
    # Annual prepay discount on vendor plans, percent.
    "plan_annual_discount_pct": (0, 90),
    # Founding-vendor commission offer: max vendors holding the override.
    "founding_vendor_cap": (1, 1000),
}

NGWEE_PLATFORM_KEYS = frozenset({"cod_cap_ngwee", "free_delivery_threshold_ngwee"})
INT_PLATFORM_KEYS = frozenset(
    {
        "reservation_ttl_min",
        "ai_guest_quota",
        "ai_free_monthly_quota",
        "ai_monthly_cap_usd",
        "release_after_delivered_hours",
        "release_after_shipped_days",
        *AI_DAILY_QUOTA_BOUNDS,
    }
)
# Tiered organiser pre-event advance (services/events/advance_policy.py). The whole
# feature stays behind feature_flags.event_organiser_advance (default OFF).
EVENT_ADVANCE_BOUNDS: dict[str, tuple[int, int]] = {
    "event_verified_organiser_advance_bps": (0, 5_000),
    "event_advance_min_kyc_tier": (1, 3),
    "event_advance_min_successful_events": (0, 50),
    "event_advance_repayment_days": (1, 90),
}
# WhatsApp price list and spending caps (docs/ops/whatsapp-cloud-api-setup.md). Whole
# micro-USD, so no floats. These only feed our own spending estimate and stop, never an order.
# A price of 0 would switch its cap off, so 1 is the lowest.
WHATSAPP_SPEND_BOUNDS: dict[str, tuple[int, int]] = {
    "wa_rate_marketing_usd_micro": (1, 1_000_000),
    "wa_rate_utility_usd_micro": (1, 1_000_000),
    "wa_rate_authentication_usd_micro": (1, 1_000_000),
    "wa_rate_service_usd_micro": (1, 1_000_000),
    "wa_service_free_monthly": (0, 1_000_000),
    "wa_cap_total_usd_micro": (0, 500_000_000),
    "wa_cap_marketing_usd_micro": (0, 500_000_000),
    "wa_budget_alert_pct": (1, 100),
    "wa_emergency_cap_pct": (100, 200),
    "wa_unknown_daily_replies": (0, 100),
}
RANGED_PLATFORM_KEYS: dict[str, tuple[int, int]] = {
    **AI_DAILY_QUOTA_BOUNDS,
    **EVENT_ADVANCE_BOUNDS,
    **WHATSAPP_SPEND_BOUNDS,
}
EDITABLE_PLATFORM_KEYS = NGWEE_PLATFORM_KEYS | INT_PLATFORM_KEYS | frozenset(RANGED_PLATFORM_KEYS)

config_router = APIRouter(prefix="/config", tags=["admin-config"])


# ---------------------------------------------------------------------------
# Per-key validation
# ---------------------------------------------------------------------------
def validate_rate_bps(rate_bps: int) -> None:
    if rate_bps < 0 or rate_bps > MAX_RATE_BPS:
        raise AppError(
            code="validation_error",
            message="rate_bps out of bounds",
            http_status=422,
            details={"rate_bps": f"must be between 0 and {MAX_RATE_BPS}"},
        )


def validate_ngwee(value: int, *, field: str) -> None:
    if value < 0:
        raise AppError(
            code="validation_error",
            message=f"{field} must be non-negative",
            http_status=422,
            details={field: "must be >= 0"},
        )


def validate_platform_value(key: str, value: int) -> None:
    if key in NGWEE_PLATFORM_KEYS:
        validate_ngwee(value, field=key)
        return

    if key == "reservation_ttl_min":
        if value < MIN_RESERVATION_TTL_MIN or value > MAX_RESERVATION_TTL_MIN:
            raise AppError(
                code="validation_error",
                message="reservation_ttl_min out of bounds",
                http_status=422,
                details={
                    "reservation_ttl_min": (
                        f"must be between {MIN_RESERVATION_TTL_MIN} and {MAX_RESERVATION_TTL_MIN}"
                    )
                },
            )
        return

    if key == "ai_guest_quota":
        if value < MIN_AI_GUEST_QUOTA or value > MAX_AI_GUEST_QUOTA:
            raise AppError(
                code="validation_error",
                message="ai_guest_quota out of bounds",
                http_status=422,
                details={
                    "ai_guest_quota": (
                        f"must be between {MIN_AI_GUEST_QUOTA} and {MAX_AI_GUEST_QUOTA}"
                    )
                },
            )
        return

    if key == "ai_free_monthly_quota":
        if value < MIN_AI_FREE_MONTHLY_QUOTA or value > MAX_AI_FREE_MONTHLY_QUOTA:
            raise AppError(
                code="validation_error",
                message="ai_free_monthly_quota out of bounds",
                http_status=422,
                details={
                    "ai_free_monthly_quota": (
                        f"must be between {MIN_AI_FREE_MONTHLY_QUOTA} "
                        f"and {MAX_AI_FREE_MONTHLY_QUOTA}"
                    )
                },
            )
        return

    if key == "ai_monthly_cap_usd":
        if value < MIN_AI_MONTHLY_CAP_USD or value > MAX_AI_MONTHLY_CAP_USD:
            raise AppError(
                code="validation_error",
                message="ai_monthly_cap_usd out of bounds",
                http_status=422,
                details={
                    "ai_monthly_cap_usd": (
                        f"must be between {MIN_AI_MONTHLY_CAP_USD} and {MAX_AI_MONTHLY_CAP_USD}"
                    )
                },
            )
        return

    if key == "release_after_delivered_hours":
        if value < MIN_RELEASE_DELIVERED_HOURS or value > MAX_RELEASE_DELIVERED_HOURS:
            raise AppError(
                code="validation_error",
                message="release_after_delivered_hours out of bounds",
                http_status=422,
                details={
                    "release_after_delivered_hours": (
                        f"must be between {MIN_RELEASE_DELIVERED_HOURS} "
                        f"and {MAX_RELEASE_DELIVERED_HOURS}"
                    )
                },
            )
        return

    if key in RANGED_PLATFORM_KEYS:
        low, high = RANGED_PLATFORM_KEYS[key]
        if value < low or value > high:
            raise AppError(
                code="validation_error",
                message=f"{key} out of bounds",
                http_status=422,
                details={key: f"must be between {low} and {high}"},
            )
        return

    if key == "release_after_shipped_days":
        if value < MIN_RELEASE_SHIPPED_DAYS or value > MAX_RELEASE_SHIPPED_DAYS:
            raise AppError(
                code="validation_error",
                message="release_after_shipped_days out of bounds",
                http_status=422,
                details={
                    "release_after_shipped_days": (
                        f"must be between {MIN_RELEASE_SHIPPED_DAYS} and {MAX_RELEASE_SHIPPED_DAYS}"
                    )
                },
            )
        return

    raise AppError(
        code="validation_error",
        message="platform config key is not editable",
        http_status=400,
        details={"key": key},
    )


def validate_zone_fee_ngwee(fee_ngwee: int) -> None:
    validate_ngwee(fee_ngwee, field="fee_ngwee")


def _extract_json_int(value: Any) -> int:
    if isinstance(value, bool):
        raise AppError(
            code="validation_error",
            message="value must be an integer",
            http_status=422,
            details={"value": "boolean not allowed"},
        )
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise AppError(
        code="validation_error",
        message="value must be an integer",
        http_status=422,
        details={"value": str(value)},
    )


def _table(client: Any, name: str) -> Any:
    return client.client.table(name)


def _single_row(data: Any, *, entity: str, key: str) -> dict[str, Any]:
    if not isinstance(data, list) or not data:
        raise AppError(
            code="not_found",
            message=f"{entity} not found",
            http_status=404,
            details={"key": key},
        )
    row = data[0]
    if not isinstance(row, dict):
        raise AppError(
            code="internal_error",
            message=f"Unexpected {entity} payload",
            http_status=500,
        )
    return row


def _audit_mutation(
    recorder: AdminAuditRecorder,
    *,
    action: str,
    entity_type: str,
    entity_id: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    recorder.record(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before=before,
        after=after,
    )


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
class CommissionRateOut(BaseModel):
    category_key: str
    rate_bps: int


class CommissionRateUpdate(BaseModel):
    rate_bps: int


class DeliveryZoneOut(BaseModel):
    zone_key: str
    label: str
    fee_ngwee: int
    active: bool


class DeliveryZoneUpdate(BaseModel):
    label: str | None = None
    fee_ngwee: int | None = None
    active: bool | None = None


class PlatformConfigOut(BaseModel):
    key: str
    value: int
    description: str | None = None


class PlatformConfigUpdate(BaseModel):
    value: int


class FeatureFlagOut(BaseModel):
    flag: str
    enabled: bool
    description: str | None = None


class FeatureFlagUpdate(BaseModel):
    enabled: bool


class CategoryOut(BaseModel):
    id: UUID
    parent_id: UUID | None
    name: str
    slug: str
    path: str
    commission_key: str
    prohibited: bool
    position: int


class CategoryUpdate(BaseModel):
    prohibited: bool | None = None
    position: int | None = None
    parent_id: UUID | None = Field(default=None)
    move_children: bool = False


class CategoryReorderItem(BaseModel):
    id: UUID
    parent_id: UUID | None = None
    position: int
    move_children: bool = False


class CategoryReorderRequest(BaseModel):
    moves: list[CategoryReorderItem] = Field(min_length=1)


# ---------------------------------------------------------------------------
# Commission rates
# ---------------------------------------------------------------------------
@config_router.get("/commissions", response_model=list[CommissionRateOut])
def list_commission_rates(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> list[CommissionRateOut]:
    response = (
        _table(service_client, "commission_rates").select("*").order("category_key").execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    return [CommissionRateOut.model_validate(row) for row in rows]


@config_router.patch("/commissions/{category_key}", response_model=CommissionRateOut)
def update_commission_rate(
    category_key: str,
    body: CommissionRateUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> CommissionRateOut:
    validate_rate_bps(body.rate_bps)

    before_row = _single_row(
        _table(service_client, "commission_rates")
        .select("*")
        .eq("category_key", category_key)
        .execute()
        .data,
        entity="commission_rate",
        key=category_key,
    )

    response = (
        _table(service_client, "commission_rates")
        .update({"rate_bps": body.rate_bps})
        .eq("category_key", category_key)
        .execute()
    )
    after_row = _single_row(
        response.data,
        entity="commission_rate",
        key=category_key,
    )

    _audit_mutation(
        recorder,
        action="config.commission.update",
        entity_type="commission_rate",
        entity_id=category_key,
        before=before_row,
        after=after_row,
    )
    return CommissionRateOut.model_validate(after_row)


# ---------------------------------------------------------------------------
# Vendor commission overrides (founding-vendor offer)
# ---------------------------------------------------------------------------
OVERRIDE_REASON_MAX = 500
OVERRIDE_MAX_FIXED_DAYS = 366


class VendorCommissionOverrideCreate(BaseModel):
    vendor_id: UUID
    rate_bps: int = 0
    # Fixed window: give ends_at (starts_at defaults to now).
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    # Founding offer: give duration_days only; the window starts when the vendor's FIRST
    # listing goes live (set by a DB trigger) and runs this many days.
    duration_days: int | None = None
    reason: str = Field(min_length=1, max_length=OVERRIDE_REASON_MAX)


class VendorCommissionOverrideOut(BaseModel):
    id: UUID
    vendor_id: UUID
    rate_bps: int
    anchor: str = "fixed"
    duration_days: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    reason: str
    created_by: UUID
    created_at: datetime
    revoked_at: datetime | None = None
    revoked_by: UUID | None = None


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


@config_router.get("/vendor-commission-overrides", response_model=list[VendorCommissionOverrideOut])
def list_vendor_commission_overrides(
    service_client: Annotated[Any, Depends(get_supabase_client)],
    vendor_id: UUID | None = None,
) -> list[VendorCommissionOverrideOut]:
    query = _table(service_client, "vendor_commission_overrides").select("*")
    if vendor_id is not None:
        query = query.eq("vendor_id", str(vendor_id))
    rows = query.order("created_at").execute().data
    return [
        VendorCommissionOverrideOut.model_validate(row)
        for row in (rows if isinstance(rows, list) else [])
    ]


@config_router.post(
    "/vendor-commission-overrides",
    response_model=VendorCommissionOverrideOut,
    status_code=201,
)
def create_vendor_commission_override(
    body: VendorCommissionOverrideCreate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> VendorCommissionOverrideOut:
    validate_rate_bps(body.rate_bps)
    now = datetime.now(UTC)
    reason = body.reason.strip()
    if not reason:
        raise AppError(code="validation_error", message="reason is required", http_status=422)
    founding = body.duration_days is not None
    if founding == (body.ends_at is not None) or (founding and body.starts_at is not None):
        raise AppError(
            code="validation_error",
            message="give either duration_days (starts at first live listing) or ends_at",
            http_status=422,
        )
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    if founding:
        assert body.duration_days is not None
        if not 1 <= body.duration_days <= 365:
            raise AppError(
                code="validation_error",
                message="duration_days must be between 1 and 365",
                http_status=422,
            )
    else:
        assert body.ends_at is not None
        starts_at = _aware(body.starts_at) if body.starts_at is not None else now
        ends_at = _aware(body.ends_at)
        if ends_at <= starts_at:
            raise AppError(
                code="validation_error",
                message="ends_at must be after starts_at",
                http_status=422,
            )
        if ends_at <= now:
            raise AppError(
                code="validation_error",
                message="ends_at must be in the future",
                http_status=422,
            )
        if ends_at - starts_at > timedelta(days=OVERRIDE_MAX_FIXED_DAYS):
            raise AppError(
                code="validation_error",
                message=f"a fixed window can be at most {OVERRIDE_MAX_FIXED_DAYS} days",
                http_status=422,
            )

    vendor_id = str(body.vendor_id)
    vendor_rows = _table(service_client, "vendors").select("id").eq("id", vendor_id).execute().data
    _single_row(vendor_rows, entity="vendor", key=vendor_id)

    existing = (
        _table(service_client, "vendor_commission_overrides")
        .select("*")
        .eq("vendor_id", vendor_id)
        .execute()
        .data
    )
    for row in existing if isinstance(existing, list) else []:
        if row.get("revoked_at") is not None:
            continue
        conflict = False
        if founding:
            # One pending/active founding row per vendor; a running fixed window conflicts too.
            conflict = row.get("anchor") == "first_live_listing" or (
                row.get("ends_at") is not None
                and _aware(datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00"))) > now
            )
        elif row.get("starts_at") is None:
            # A pending founding row: a fixed window may not sit beside it.
            conflict = True
        elif row.get("ends_at") is not None:
            assert starts_at is not None and ends_at is not None
            other_start = _aware(
                datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00"))
            )
            other_end = _aware(datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00")))
            conflict = other_start < ends_at and starts_at < other_end
        if conflict:
            raise AppError(
                code="conflict",
                message="An active commission override already covers this period",
                http_status=409,
                details={"override_id": str(row.get("id"))},
            )

    try:
        response = (
            _table(service_client, "vendor_commission_overrides")
            .insert(
                {
                    "vendor_id": vendor_id,
                    "rate_bps": body.rate_bps,
                    "anchor": "first_live_listing" if founding else "fixed",
                    "duration_days": body.duration_days,
                    "starts_at": starts_at.isoformat() if starts_at else None,
                    "ends_at": ends_at.isoformat() if ends_at else None,
                    "reason": reason,
                    "created_by": recorder.actor_id,
                }
            )
            .execute()
        )
    except Exception as exc:  # DB overlap guard (23P01) when two admins race
        if any(m in str(exc) for m in ("overlaps", "23P01", "23505", "duplicate key")):
            raise AppError(
                code="conflict",
                message="An active commission override already covers this period",
                http_status=409,
            ) from exc
        if "founding vendor cap" in str(exc):
            raise AppError(
                code="conflict",
                message="Founding vendor cap reached",
                http_status=409,
            ) from exc
        raise
    created = _single_row(response.data, entity="vendor_commission_override", key=vendor_id)

    _audit_mutation(
        recorder,
        action="config.vendor_commission_override.create",
        entity_type="vendor_commission_override",
        entity_id=str(created["id"]),
        before=None,
        after=created,
    )
    return VendorCommissionOverrideOut.model_validate(created)


@config_router.post(
    "/vendor-commission-overrides/{override_id}/revoke",
    response_model=VendorCommissionOverrideOut,
)
def revoke_vendor_commission_override(
    override_id: UUID,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> VendorCommissionOverrideOut:
    key = str(override_id)
    before_row = _single_row(
        _table(service_client, "vendor_commission_overrides")
        .select("*")
        .eq("id", key)
        .execute()
        .data,
        entity="vendor_commission_override",
        key=key,
    )
    if before_row.get("revoked_at") is not None:
        raise AppError(
            code="conflict",
            message="Override already revoked",
            http_status=409,
            details={"override_id": key},
        )
    response = (
        _table(service_client, "vendor_commission_overrides")
        .update({"revoked_at": datetime.now(UTC).isoformat(), "revoked_by": recorder.actor_id})
        .eq("id", key)
        .execute()
    )
    after_row = _single_row(response.data, entity="vendor_commission_override", key=key)
    _audit_mutation(
        recorder,
        action="config.vendor_commission_override.revoke",
        entity_type="vendor_commission_override",
        entity_id=key,
        before=before_row,
        after=after_row,
    )
    return VendorCommissionOverrideOut.model_validate(after_row)


# ---------------------------------------------------------------------------
# Delivery zones
# ---------------------------------------------------------------------------
@config_router.get("/delivery-zones", response_model=list[DeliveryZoneOut])
def list_delivery_zones(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> list[DeliveryZoneOut]:
    response = _table(service_client, "delivery_zones").select("*").order("zone_key").execute()
    rows = response.data if isinstance(response.data, list) else []
    return [DeliveryZoneOut.model_validate(row) for row in rows]


@config_router.patch("/delivery-zones/{zone_key}", response_model=DeliveryZoneOut)
def update_delivery_zone(
    zone_key: str,
    body: DeliveryZoneUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> DeliveryZoneOut:
    if body.fee_ngwee is not None:
        validate_zone_fee_ngwee(body.fee_ngwee)

    before_row = _single_row(
        _table(service_client, "delivery_zones")
        .select("*")
        .eq("zone_key", zone_key)
        .execute()
        .data,
        entity="delivery_zone",
        key=zone_key,
    )

    patch: dict[str, Any] = {}
    if body.label is not None:
        patch["label"] = body.label
    if body.fee_ngwee is not None:
        patch["fee_ngwee"] = body.fee_ngwee
    if body.active is not None:
        patch["active"] = body.active

    if not patch:
        raise AppError(
            code="validation_error",
            message="No fields to update",
            http_status=400,
        )

    response = (
        _table(service_client, "delivery_zones").update(patch).eq("zone_key", zone_key).execute()
    )
    after_row = _single_row(response.data, entity="delivery_zone", key=zone_key)

    _audit_mutation(
        recorder,
        action="config.delivery_zone.update",
        entity_type="delivery_zone",
        entity_id=zone_key,
        before=before_row,
        after=after_row,
    )
    return DeliveryZoneOut.model_validate(after_row)


# ---------------------------------------------------------------------------
# Platform config
# ---------------------------------------------------------------------------
@config_router.get("/platform", response_model=list[PlatformConfigOut])
def list_platform_config(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> list[PlatformConfigOut]:
    response = (
        _table(service_client, "platform_config")
        .select("key,value,description")
        .in_("key", list(EDITABLE_PLATFORM_KEYS))
        .order("key")
        .execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    result: list[PlatformConfigOut] = []
    for row in rows:
        result.append(
            PlatformConfigOut(
                key=str(row["key"]),
                value=_extract_json_int(row["value"]),
                description=row.get("description"),
            )
        )
    return result


@config_router.patch("/platform/{key}", response_model=PlatformConfigOut)
def update_platform_config(
    key: str,
    body: PlatformConfigUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> PlatformConfigOut:
    if key not in EDITABLE_PLATFORM_KEYS:
        raise AppError(
            code="validation_error",
            message="platform config key is not editable",
            http_status=400,
            details={"key": key},
        )

    validate_platform_value(key, body.value)

    before_row = _single_row(
        _table(service_client, "platform_config").select("*").eq("key", key).execute().data,
        entity="platform_config",
        key=key,
    )
    before_value = _extract_json_int(before_row["value"])

    response = (
        _table(service_client, "platform_config")
        .update({"value": body.value})
        .eq("key", key)
        .execute()
    )
    after_row = _single_row(response.data, entity="platform_config", key=key)

    _audit_mutation(
        recorder,
        action="config.platform.update",
        entity_type="platform_config",
        entity_id=key,
        before={"key": key, "value": before_value},
        after={"key": key, "value": body.value},
    )
    return PlatformConfigOut(
        key=key,
        value=body.value,
        description=after_row.get("description"),
    )


# ---------------------------------------------------------------------------
# Platform TPIN (Convergeo's own Turnover Tax number, printed on receipts and invoices)
# ---------------------------------------------------------------------------
PLATFORM_TPIN_KEY = "invoice_platform_tpin"


class PlatformTpinOut(BaseModel):
    tpin: str | None


class PlatformTpinUpdate(BaseModel):
    # None (or blank) clears the setting; receipts then fall back to INVOICE_PLATFORM_TPIN.
    tpin: str | None = None
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("tpin")
    @classmethod
    def _ten_digits(cls, value: str | None) -> str | None:
        cleaned = "".join((value or "").split())
        if not cleaned:
            return None
        if not (cleaned.isascii() and cleaned.isdigit() and len(cleaned) == 10):
            raise ValueError("TPIN must be exactly 10 digits")
        return cleaned


def _read_platform_tpin(service_client: Any) -> str | None:
    rows = (
        _table(service_client, "platform_config")
        .select("value")
        .eq("key", PLATFORM_TPIN_KEY)
        .execute()
        .data
    )
    if isinstance(rows, list) and rows:
        value = rows[0].get("value")
        return str(value).strip() or None if value is not None else None
    return None


@config_router.get("/platform-tpin", response_model=PlatformTpinOut)
def get_platform_tpin(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> PlatformTpinOut:
    return PlatformTpinOut(tpin=_read_platform_tpin(service_client))


@config_router.put("/platform-tpin", response_model=PlatformTpinOut)
def set_platform_tpin(
    body: PlatformTpinUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> PlatformTpinOut:
    before = _read_platform_tpin(service_client)
    _table(service_client, "platform_config").upsert(
        {
            "key": PLATFORM_TPIN_KEY,
            # jsonb scalar; clearing stores an empty string so receipts fall back to the env.
            "value": body.tpin or "",
            "description": "Convergeo's own TPIN, printed on receipts and invoices",
        },
        on_conflict="key",
    ).execute()
    recorder.record(
        action="config.platform_tpin.update",
        entity_type="platform_config",
        entity_id=PLATFORM_TPIN_KEY,
        before={"key": PLATFORM_TPIN_KEY, "tpin": before},
        after={"key": PLATFORM_TPIN_KEY, "tpin": body.tpin},
        reason=body.reason,
    )
    return PlatformTpinOut(tpin=body.tpin)


# ---------------------------------------------------------------------------
# Feature flags
# ---------------------------------------------------------------------------
@config_router.get("/flags", response_model=list[FeatureFlagOut])
def list_feature_flags(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> list[FeatureFlagOut]:
    response = _table(service_client, "feature_flags").select("*").order("flag").execute()
    rows = response.data if isinstance(response.data, list) else []
    return [FeatureFlagOut.model_validate(row) for row in rows]


@config_router.patch("/flags/{flag}", response_model=FeatureFlagOut)
def update_feature_flag(
    flag: str,
    body: FeatureFlagUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> FeatureFlagOut:
    before_row = _single_row(
        _table(service_client, "feature_flags").select("*").eq("flag", flag).execute().data,
        entity="feature_flag",
        key=flag,
    )

    response = (
        _table(service_client, "feature_flags")
        .update({"enabled": body.enabled})
        .eq("flag", flag)
        .execute()
    )
    after_row = _single_row(response.data, entity="feature_flag", key=flag)

    _audit_mutation(
        recorder,
        action="config.feature_flag.update",
        entity_type="feature_flag",
        entity_id=flag,
        before=before_row,
        after=after_row,
    )
    return FeatureFlagOut.model_validate(after_row)


# ---------------------------------------------------------------------------
# Busy mode (level 0-4 overlay; never touches cart/checkout/payments)
# ---------------------------------------------------------------------------
class BusyModeOut(BaseModel):
    level: int
    label: str
    paused_features: list[str]


class BusyModeUpdate(BaseModel):
    level: int = Field(ge=busy_mode.MIN_LEVEL, le=busy_mode.MAX_LEVEL)


def _busy_out(level: int) -> BusyModeOut:
    return BusyModeOut(
        level=level,
        label=busy_mode.LEVEL_LABELS[level],
        paused_features=busy_mode.paused_features(level),
    )


@config_router.get("/busy-mode", response_model=BusyModeOut)
def get_busy_mode(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> BusyModeOut:
    # Read straight from the table (not the 30 s cache) so admins see what is stored.
    return _busy_out(busy_mode._read_level(service_client))


@config_router.put("/busy-mode", response_model=BusyModeOut)
def set_busy_mode(
    body: BusyModeUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> BusyModeOut:
    before_level = busy_mode._read_level(service_client)
    _table(service_client, "platform_config").upsert(
        {
            "key": busy_mode.LEVEL_KEY,
            "value": body.level,
            "description": "Busy mode level 0-4 (pauses nice-to-have features only)",
        },
        on_conflict="key",
    ).execute()
    busy_mode.clear_cache()
    _audit_mutation(
        recorder,
        action="config.busy_mode.update",
        entity_type="platform_config",
        entity_id=busy_mode.LEVEL_KEY,
        before={"key": busy_mode.LEVEL_KEY, "value": before_level},
        after={"key": busy_mode.LEVEL_KEY, "value": body.level},
    )
    return _busy_out(body.level)


# ---------------------------------------------------------------------------
# Category tree
# ---------------------------------------------------------------------------
def _load_categories(service_client: Any) -> list[dict[str, Any]]:
    response = (
        _table(service_client, "categories")
        .select("id,parent_id,name,slug,path,commission_key,prohibited,position")
        .eq("umbrella", "product")
        .order("position")
        .execute()
    )
    return response.data if isinstance(response.data, list) else []


def _children_of(categories: list[dict[str, Any]], parent_id: str) -> list[dict[str, Any]]:
    return [row for row in categories if str(row.get("parent_id")) == parent_id]


def _compute_path(
    categories_by_id: dict[str, dict[str, Any]],
    *,
    parent_id: str | None,
    slug: str,
) -> str:
    if parent_id is None:
        return slug
    parent = categories_by_id.get(parent_id)
    if parent is None:
        return slug
    return f"{parent['path']}/{slug}"


def _descendant_ids(categories: list[dict[str, Any]], root_id: str) -> list[str]:
    result: list[str] = []
    queue = [root_id]
    while queue:
        current = queue.pop(0)
        for child in categories:
            if str(child.get("parent_id")) == current:
                child_id = str(child["id"])
                result.append(child_id)
                queue.append(child_id)
    return result


@config_router.get("/categories", response_model=list[CategoryOut])
def list_categories(
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> list[CategoryOut]:
    rows = _load_categories(service_client)
    return [CategoryOut.model_validate(row) for row in rows]


def _apply_category_parent_change(
    service_client: Any,
    *,
    category_id: str,
    new_parent_id: str | None,
    move_children: bool,
    categories: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    categories_by_id = {str(row["id"]): row for row in categories}
    target = categories_by_id.get(category_id)
    if target is None:
        raise AppError(
            code="not_found",
            message="category not found",
            http_status=404,
            details={"id": category_id},
        )

    children = _children_of(categories, category_id)
    parent_changing = (
        new_parent_id != str(target["parent_id"])
        if target.get("parent_id")
        else new_parent_id is not None
    )

    if parent_changing and children and not move_children:
        raise AppError(
            code="orphan_children",
            message="Category has children; set move_children=true to move subtree",
            http_status=409,
            details={
                "id": category_id,
                "child_ids": [str(child["id"]) for child in children],
            },
        )

    if new_parent_id == category_id:
        raise AppError(
            code="validation_error",
            message="Category cannot be its own parent",
            http_status=422,
            details={"parent_id": new_parent_id},
        )

    if new_parent_id is not None and new_parent_id not in categories_by_id:
        raise AppError(
            code="not_found",
            message="parent category not found",
            http_status=404,
            details={"parent_id": new_parent_id},
        )

    if new_parent_id is not None:
        descendants = set(_descendant_ids(categories, category_id))
        if new_parent_id in descendants:
            raise AppError(
                code="validation_error",
                message="Cannot move category under its own descendant",
                http_status=422,
                details={"parent_id": new_parent_id},
            )

    updated_rows: list[dict[str, Any]] = []
    slug = str(target["slug"])

    if parent_changing:
        target["parent_id"] = new_parent_id
        target["path"] = _compute_path(
            categories_by_id,
            parent_id=new_parent_id,
            slug=slug,
        )
        _table(service_client, "categories").update(
            {"parent_id": new_parent_id, "path": target["path"]}
        ).eq("id", category_id).execute()
        updated_rows.append(dict(target))

        if move_children and children:
            refreshed_by_id = {**categories_by_id, category_id: target}
            for child in children:
                child_id = str(child["id"])
                child_slug = str(child["slug"])
                child_path = _compute_path(
                    refreshed_by_id,
                    parent_id=category_id,
                    slug=child_slug,
                )
                child["path"] = child_path
                refreshed_by_id[child_id] = child
                _table(service_client, "categories").update({"path": child_path}).eq(
                    "id", child_id
                ).execute()
                updated_rows.append(dict(child))
                for grandchild_id in _descendant_ids(categories, child_id):
                    grandchild = refreshed_by_id[grandchild_id]
                    grand_path = _compute_path(
                        refreshed_by_id,
                        parent_id=str(grandchild.get("parent_id")),
                        slug=str(grandchild["slug"]),
                    )
                    grandchild["path"] = grand_path
                    refreshed_by_id[grandchild_id] = grandchild
                    _table(service_client, "categories").update({"path": grand_path}).eq(
                        "id", grandchild_id
                    ).execute()
                    updated_rows.append(dict(grandchild))

    return target, updated_rows


@config_router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: UUID,
    body: CategoryUpdate,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> CategoryOut:
    category_id_str = str(category_id)
    categories = _load_categories(service_client)
    before_row = _single_row(
        [row for row in categories if str(row["id"]) == category_id_str],
        entity="category",
        key=category_id_str,
    )

    patch: dict[str, Any] = {}
    if body.prohibited is not None:
        patch["prohibited"] = body.prohibited
    if body.position is not None:
        patch["position"] = body.position

    parent_provided = "parent_id" in body.model_fields_set
    if parent_provided:
        new_parent_id = str(body.parent_id) if body.parent_id is not None else None
        _apply_category_parent_change(
            service_client,
            category_id=category_id_str,
            new_parent_id=new_parent_id,
            move_children=body.move_children,
            categories=categories,
        )

    if patch:
        _table(service_client, "categories").update(patch).eq("id", category_id_str).execute()

    after_row = _single_row(
        _table(service_client, "categories")
        .select("id,parent_id,name,slug,path,commission_key,prohibited,position")
        .eq("id", category_id_str)
        .execute()
        .data,
        entity="category",
        key=category_id_str,
    )

    _audit_mutation(
        recorder,
        action="config.category.update",
        entity_type="category",
        entity_id=category_id_str,
        before=before_row,
        after=after_row,
    )
    return CategoryOut.model_validate(after_row)


@config_router.post("/categories/reorder", response_model=list[CategoryOut])
def reorder_categories(
    body: CategoryReorderRequest,
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> list[CategoryOut]:
    categories = _load_categories(service_client)
    before_snapshot = [dict(row) for row in categories]
    updated: list[CategoryOut] = []

    for move in body.moves:
        category_id_str = str(move.id)
        new_parent_id = str(move.parent_id) if move.parent_id is not None else None
        categories = _load_categories(service_client)
        _apply_category_parent_change(
            service_client,
            category_id=category_id_str,
            new_parent_id=new_parent_id,
            move_children=move.move_children,
            categories=categories,
        )
        _table(service_client, "categories").update({"position": move.position}).eq(
            "id", category_id_str
        ).execute()
        row = _single_row(
            _table(service_client, "categories")
            .select("id,parent_id,name,slug,path,commission_key,prohibited,position")
            .eq("id", category_id_str)
            .execute()
            .data,
            entity="category",
            key=category_id_str,
        )
        updated.append(CategoryOut.model_validate(row))

    after_snapshot = _load_categories(service_client)
    _audit_mutation(
        recorder,
        action="config.category.reorder",
        entity_type="category_tree",
        entity_id="reorder",
        before={"categories": before_snapshot},
        after={"categories": after_snapshot},
    )
    return updated


# Mount on admin_base so authz + audit route class apply automatically.
admin_router.include_router(config_router)
