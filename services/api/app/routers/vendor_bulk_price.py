"""Vendor bulk price edit: read-only preview and all-or-nothing, idempotent apply.

Every row goes through the same guards as ``PATCH /vendor/listings/{id}`` (see
``services/listings/price_guards.py`` and ``services/listings/bulk_price.py``). The write is one
Postgres function (``apply_vendor_bulk_price``): a single transaction, idempotent on
``(vendor_id, operation_id)``, so a batch is never half-applied and a retry returns the
original result.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Annotated, Any, Literal

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.vendor_listings_manage import _load_vendor_for_owner, _trigger_cart_revalidation
from app.schemas.base import StrictModel
from app.services.customer_cache.listing_revalidate import revalidate_listings_change
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.listings.bulk_price import (
    MAX_BULK_LISTINGS,
    BulkPriceRow,
    build_bulk_price_rows,
)
from app.services.pilot_hide import VENDOR_BULK_PRICE_FLAG, require_pilot_hide
from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import Field, model_validator

logger = logging.getLogger(__name__)


def _require_vendor_bulk_price(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> None:
    require_pilot_hide(service_client, VENDOR_BULK_PRICE_FLAG)


router = APIRouter(
    prefix="/vendor/listings/bulk-price",
    tags=["vendor-listings"],
    dependencies=[Depends(_require_vendor_bulk_price), Depends(enforce_registered_policy)],
)

AdjustmentKind = Literal["delta_ngwee", "percent_bps"]
_ID_CHUNK = 50  # keeps the PostgREST ?id=in.(...) URL short
_MAX_DELTA_NGWEE = 100_000_000
_MIN_PERCENT_BPS = -9_999
_MAX_PERCENT_BPS = 100_000

_RPC_ERRORS: dict[str, tuple[str, int]] = {
    "BP001": ("bulk_price_stale", 409),
    "BP002": ("bulk_price_listing_not_found", 422),
    "BP003": ("bulk_price_operation_reused", 409),
    "BP004": ("bulk_price_invalid_items", 422),
    "BP005": ("bulk_price_guard_failed", 422),
}


class BulkPriceRequest(StrictModel):
    listing_ids: list[str] = Field(min_length=1, max_length=MAX_BULK_LISTINGS)
    adjustment_kind: AdjustmentKind
    adjustment_value: int

    @model_validator(mode="after")
    def adjustment_in_range(self) -> BulkPriceRequest:
        value = self.adjustment_value
        if self.adjustment_kind == "delta_ngwee":
            ok = value != 0 and abs(value) <= _MAX_DELTA_NGWEE
        else:
            ok = value != 0 and _MIN_PERCENT_BPS <= value <= _MAX_PERCENT_BPS
        if not ok:
            raise ValueError("adjustment_value is out of range")
        return self


class BulkPriceApplyRequest(BulkPriceRequest):
    operation_id: str = Field(
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    )


class BulkPriceLine(StrictModel):
    listing_id: str
    title: str
    old_price_ngwee: int | None
    new_price_ngwee: int | None
    skip_reason: str | None
    warnings: list[str]


class BulkPricePreviewResponse(StrictModel):
    lines: list[BulkPriceLine]
    blocked_count: int


class BulkPriceApplyResponse(StrictModel):
    batch_id: str
    operation_id: str
    applied_count: int
    idempotent_replay: bool
    affected_carts: int
    lines: list[BulkPriceLine]


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _load_listings(
    service_client: ServiceRoleClient,
    vendor_id: str,
    listing_ids: list[str],
) -> dict[str, dict[str, Any]]:
    # Scoped to the caller's vendor in the query itself: another vendor's listing never even
    # loads, and is reported exactly like a missing one.
    found: dict[str, dict[str, Any]] = {}
    for start in range(0, len(listing_ids), _ID_CHUNK):
        found.update(
            _load_listing_chunk(service_client, vendor_id, listing_ids[start : start + _ID_CHUNK])
        )
    return found


def _load_listing_chunk(
    service_client: ServiceRoleClient,
    vendor_id: str,
    listing_ids: list[str],
) -> dict[str, dict[str, Any]]:
    response = (
        service_client.client.table("vendor_listings")
        .select(
            "id, vendor_id, status, price_ngwee, compare_at_ngwee, price_tiers, pricing_mode, "
            "title_override, "
            "products(name, categories(path))"
        )
        .eq("vendor_id", vendor_id)
        .in_("id", listing_ids)
        .execute()
    )
    return {str(row["id"]): row for row in _rows(response) if row.get("id")}


def _serialize_rows(rows: list[BulkPriceRow]) -> list[BulkPriceLine]:
    return [
        BulkPriceLine(
            listing_id=row.listing_id,
            title=row.title,
            old_price_ngwee=row.old_price_ngwee,
            new_price_ngwee=row.new_price_ngwee,
            skip_reason=row.skip_reason,
            warnings=row.warnings,
        )
        for row in rows
    ]


def _compute_rows(
    service_client: ServiceRoleClient,
    vendor_id: str,
    body: BulkPriceRequest,
) -> list[BulkPriceRow]:
    unique_ids = list(dict.fromkeys(body.listing_ids))
    listings = _load_listings(service_client, vendor_id, unique_ids)
    return build_bulk_price_rows(
        listing_ids=unique_ids,
        listings_by_id=listings,
        vendor_id=vendor_id,
        adjustment_kind=body.adjustment_kind,
        adjustment_value=body.adjustment_value,
    )


def request_hash(body: BulkPriceRequest) -> str:
    """Fingerprint of what the vendor asked for: sorted unique listing ids, kind and value."""
    canonical = json.dumps(
        {
            "listing_ids": sorted({lid.lower() for lid in body.listing_ids}),
            "adjustment_kind": body.adjustment_kind,
            "adjustment_value": body.adjustment_value,
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _lines_from_rpc(data: dict[str, Any]) -> list[BulkPriceLine]:
    return [
        BulkPriceLine(
            listing_id=str(line["listing_id"]),
            title=str(line.get("title") or ""),
            old_price_ngwee=line.get("old_price_ngwee"),
            new_price_ngwee=line.get("new_price_ngwee"),
            skip_reason=None,
            warnings=list(line.get("warnings") or []),
        )
        for line in data.get("lines") or []
        if isinstance(line, dict)
    ]


def _map_rpc_error(exc: Exception) -> AppError | None:
    text = f"{getattr(exc, 'code', '')} {exc}"
    for code, (error_code, status) in _RPC_ERRORS.items():
        if code in text:
            return AppError(
                code=error_code,
                message="Bulk price update was not applied; nothing was changed",
                http_status=status,
                details={"message_key": f"vendor.listings.bulk.errors.{error_code}"},
            )
    return None


def _existing_batch(
    service_client: ServiceRoleClient,
    vendor_id: str,
    operation_id: str,
) -> dict[str, Any] | None:
    rows = _rows(
        service_client.client.table("vendor_price_change_batches")
        .select("id, request_hash, applied_count")
        .eq("vendor_id", vendor_id)
        .eq("operation_id", operation_id)
        .execute()
    )
    return rows[0] if rows else None


def _replay_response(
    service_client: ServiceRoleClient,
    batch: dict[str, Any],
    body: BulkPriceApplyRequest,
) -> BulkPriceApplyResponse:
    if batch["request_hash"] != request_hash(body):
        raise AppError(
            code="bulk_price_operation_reused",
            message="operation_id was already used for a different request",
            http_status=409,
            details={"message_key": "vendor.listings.bulk.errors.bulk_price_operation_reused"},
        )
    items = _rows(
        service_client.client.table("vendor_price_change_batch_items")
        .select("listing_id, title, old_price_ngwee, new_price_ngwee, warnings")
        .eq("batch_id", batch["id"])
        .order("created_at")
        .execute()
    )
    return BulkPriceApplyResponse(
        batch_id=str(batch["id"]),
        operation_id=body.operation_id,
        applied_count=int(batch["applied_count"]),
        idempotent_replay=True,
        affected_carts=0,
        lines=_lines_from_rpc({"lines": items}),
    )


@router.post("/preview", response_model=BulkPricePreviewResponse)
async def preview_bulk_price(
    body: BulkPriceRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> BulkPricePreviewResponse:
    """Read-only: computes the same rows ``apply`` would, and never writes."""
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    rows = _compute_rows(service_client, str(vendor["id"]), body)
    return BulkPricePreviewResponse(
        lines=_serialize_rows(rows),
        blocked_count=sum(1 for row in rows if row.skip_reason is not None),
    )


@router.post("/apply", response_model=BulkPriceApplyResponse)
async def apply_bulk_price(
    body: BulkPriceApplyRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    background_tasks: BackgroundTasks,
) -> BulkPriceApplyResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    vendor_id = str(vendor["id"])

    # A retry must return the original result, not re-run the guards against prices the
    # first attempt already changed.
    existing = _existing_batch(service_client, vendor_id, body.operation_id)
    if existing is not None:
        return _replay_response(service_client, existing, body)

    rows = _compute_rows(service_client, vendor_id, body)
    blocked = [row for row in rows if row.skip_reason is not None]
    if blocked:
        raise AppError(
            code="bulk_price_rejected",
            message="Some listings cannot be repriced; nothing was changed",
            http_status=422,
            details={
                "message_key": "vendor.listings.bulk.errors.rejected",
                "rejected_count": len(blocked),
                "lines": [
                    {
                        "listing_id": row.listing_id,
                        "title": row.title,
                        "skip_reason": row.skip_reason,
                    }
                    for row in blocked
                ],
            },
        )

    # Sorted so overlapping batches take row locks in one global order (no deadlocks).
    items = [
        {
            "listing_id": row.listing_id,
            "title": row.title,
            "old_price_ngwee": row.old_price_ngwee,
            "new_price_ngwee": row.new_price_ngwee,
            "warnings": row.warnings,
        }
        for row in sorted(rows, key=lambda row: row.listing_id)
    ]
    try:
        response = service_client.client.rpc(
            "apply_vendor_bulk_price",
            {
                "p_vendor_id": vendor_id,
                "p_actor_user_id": current_user.id,
                "p_operation_id": body.operation_id,
                "p_adjustment_kind": body.adjustment_kind,
                "p_adjustment_value": body.adjustment_value,
                "p_request_hash": request_hash(body),
                "p_items": items,
            },
        ).execute()
    except Exception as exc:
        mapped = _map_rpc_error(exc)
        if mapped is not None:
            raise mapped from exc
        raise
    data = getattr(response, "data", None)
    if not isinstance(data, dict) or "batch_id" not in data:
        raise AppError(
            code="bulk_price_batch_failed",
            message="Bulk price update failed; nothing was changed",
            http_status=500,
        )

    replay = bool(data.get("replay"))
    affected_carts = 0
    if not replay:
        # Carts are informed after the commit; a failure here must not undo or fail the batch.
        for row in rows:
            try:
                summary = _trigger_cart_revalidation(service_client, row.listing_id)
                affected_carts += summary.affected_carts
            except Exception:
                logger.warning("bulk_price_cart_revalidation_failed", exc_info=True)
        background_tasks.add_task(
            revalidate_listings_change,
            service_client,
            listing_ids=[row.listing_id for row in rows],
        )
    return BulkPriceApplyResponse(
        batch_id=str(data["batch_id"]),
        operation_id=body.operation_id,
        applied_count=int(data.get("applied_count") or 0),
        idempotent_replay=replay,
        affected_carts=affected_carts,
        lines=_lines_from_rpc(data),
    )
