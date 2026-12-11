"""Admin-assisted vendor onboarding: load a vendor's listing pack as DRAFTS.

Concierge onboarding (pilot): an admin loads a vendor's product list on the
vendor's behalf. Safety rules, all enforced here and covered by tests:

* every row is forced to ``draft`` — nothing goes live without the vendor's OK
  (the vendor publishes from their own app after reviewing the preview);
* suspended vendors (the demo shops) are refused and never touched;
* ``vendor_id`` in the file is ignored — the vendor comes from the URL only;
* photos are attached only as already-uploaded Cloudinary public ids, at most
  8 per listing; no AI imagery, no price inference (price comes from the file).
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import SupabaseServiceClient, get_supabase_client
from app.errors import AppError
from app.routers.listing_images import MAX_IMAGES_PER_LISTING
from app.schemas.base import StrictModel
from app.services.kyc.caps import load_vendor_cap_limits_by_id
from app.services.kyc.eligibility import resolve_vendor_eligibility
from app.services.listings.csv_import import (
    MAX_CSV_ROWS,
    import_listing_rows,
    preview_import_rows,
)
from fastapi import APIRouter, Depends, Query
from pydantic import Field

router = APIRouter(
    prefix="/admin/vendors",
    tags=["admin-vendor-pack"],
    dependencies=[Depends(enforce_registered_policy)],
)

PHOTO_COLUMN = "photo_public_ids"
_PUBLIC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-./]{0,499}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_BLOCKED_VENDOR_STATUSES = frozenset({"suspended", "banned", "rejected", "closed"})


class VendorPackRequest(StrictModel):
    """Listing CSV rows as string cells, plus optional ``photo_public_ids``
    (semicolon-separated Cloudinary public ids, first = main photo)."""

    rows: list[dict[str, str]] = Field(min_length=1, max_length=MAX_CSV_ROWS)


class PackRowResult(StrictModel):
    row: int
    sku: str | None = None
    ok: bool
    errors: list[str]
    listing_id: str | None = None
    photos_attached: int = 0


class VendorPackResponse(StrictModel):
    vendor_id: str
    applied: bool
    total: int
    ok: int
    rejected: int
    rows: list[PackRowResult]


def _parse_photos(raw: str | None) -> tuple[list[str], list[str]]:
    ids: list[str] = []
    errors: list[str] = []
    for part in (raw or "").split(";"):
        value = part.strip()
        if not value:
            continue
        if ".." in value or not _PUBLIC_ID.match(value):
            errors.append(f"photo_public_ids: invalid public id {value!r}")
        elif value not in ids:
            ids.append(value)
    if len(ids) > MAX_IMAGES_PER_LISTING:
        errors.append(f"photo_public_ids: at most {MAX_IMAGES_PER_LISTING} photos per listing")
    return ids, errors


def _load_vendor(service: SupabaseServiceClient, vendor_id: str) -> dict[str, Any]:
    if not _UUID.match(vendor_id.lower()):
        raise AppError(code="validation_error", message="vendor_id must be a UUID", http_status=422)
    response = (
        service.client.table("vendors").select("*").eq("id", vendor_id).maybe_single().execute()
    )
    row = getattr(response, "data", None)
    if isinstance(row, list):
        row = row[0] if row else None
    if not isinstance(row, dict):
        raise AppError(code="not_found", message="Vendor not found", http_status=404)
    if str(row.get("status") or "").lower() in _BLOCKED_VENDOR_STATUSES:
        raise AppError(
            code="vendor_not_eligible",
            message="Listings cannot be loaded for a suspended vendor",
            http_status=409,
            details={"vendor_id": vendor_id, "status": row.get("status")},
        )
    return row


def _prepare_rows(
    rows: list[dict[str, str]],
) -> tuple[list[dict[str, str]], list[list[str]], list[list[str]]]:
    clean: list[dict[str, str]] = []
    photos: list[list[str]] = []
    photo_errors: list[list[str]] = []
    for raw in rows:
        row = {k: v for k, v in raw.items() if k not in {PHOTO_COLUMN, "vendor_id"}}
        row["status"] = "draft"  # forced: vendor approves before anything is live
        ids, errs = _parse_photos(raw.get(PHOTO_COLUMN))
        clean.append(row)
        photos.append(ids)
        photo_errors.append(errs)
    return clean, photos, photo_errors


def _attach_photos(service: SupabaseServiceClient, listing_id: str, public_ids: list[str]) -> int:
    existing = (
        service.client.table("listing_images")
        .select("id, cloudinary_public_id, position")
        .eq("listing_id", listing_id)
        .execute()
    )
    data: list[dict[str, Any]] = [
        r for r in (existing.data if isinstance(existing.data, list) else []) if isinstance(r, dict)
    ]
    have = {str(r.get("cloudinary_public_id")) for r in data}
    used = {int(str(r.get("position") or 0)) for r in data}
    attached = 0
    for public_id in public_ids:
        if public_id in have:
            continue
        position = next((p for p in range(1, MAX_IMAGES_PER_LISTING + 1) if p not in used), None)
        if position is None:
            break
        service.client.table("listing_images").insert(
            {"listing_id": listing_id, "cloudinary_public_id": public_id, "position": position}
        ).execute()
        used.add(position)
        attached += 1
    return attached


@router.post("/{vendor_id}/listing-pack", response_model=VendorPackResponse)
def load_listing_pack(
    vendor_id: str,
    body: VendorPackRequest,
    _actor: Annotated[CurrentUser, Depends(require_role("admin", "superadmin"))],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
    apply: Annotated[bool, Query()] = False,
) -> VendorPackResponse:
    """Dry-run by default (``apply=false`` writes nothing); ``apply=true`` creates drafts."""
    vendor = _load_vendor(service, vendor_id)
    limits = load_vendor_cap_limits_by_id(service, vendor_id, vendor_row=vendor)
    wholesale = resolve_vendor_eligibility(service, vendor_id, vendor_row=vendor).can_wholesale
    rows, photos, photo_errors = _prepare_rows(body.rows)
    client = service.client

    results: list[PackRowResult] = []
    if not apply:
        preview = preview_import_rows(
            client, limits=limits, rows=rows, wholesale_eligible=wholesale
        )
        for item, errs in zip(preview.rows, photo_errors, strict=True):
            all_errors = [*item.errors, *errs]
            results.append(
                PackRowResult(row=item.row, sku=item.sku, ok=not all_errors, errors=all_errors)
            )
    else:
        # Rows with bad photo ids are not imported at all (no half-loaded listings).
        importable = [r for r, errs in zip(rows, photo_errors, strict=True) if not errs]
        summary = import_listing_rows(
            client,
            vendor_id=vendor_id,
            limits=limits,
            rows=importable,
            wholesale_eligible=wholesale,
        )
        outcome = iter(summary.rows)
        for index, (row, errs) in enumerate(zip(rows, photo_errors, strict=True), start=1):
            if errs:
                results.append(PackRowResult(row=index, sku=row.get("sku"), ok=False, errors=errs))
                continue
            res = next(outcome)
            attached = 0
            if res.ok and res.listing_id and photos[index - 1]:
                attached = _attach_photos(service, res.listing_id, photos[index - 1])
            results.append(
                PackRowResult(
                    row=index,
                    sku=row.get("sku"),
                    ok=res.ok,
                    errors=res.errors,
                    listing_id=res.listing_id,
                    photos_attached=attached,
                )
            )
    ok = sum(1 for r in results if r.ok)
    return VendorPackResponse(
        vendor_id=vendor_id,
        applied=apply,
        total=len(results),
        ok=ok,
        rejected=len(results) - ok,
        rows=results,
    )
