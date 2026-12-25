"""Admin-assisted vendor onboarding: load a vendor's listing pack as DRAFTS.

Concierge onboarding (pilot): an admin loads a vendor's product list on the
vendor's behalf, before KYC is finished. Safety rules, all enforced here and
covered by tests:

* every row is forced to ``draft`` — nothing goes live without the vendor's OK
  (the vendor publishes from their own app after reviewing the preview);
* only ``active`` and ``pending_kyc`` vendors are accepted (allowlist); the
  suspended demo shops, drafts, and compliance-suspended vendors are refused;
* an SKU that already exists as a non-draft listing (active/paused) is rejected
  in both the preview and the apply — the pack can never unpublish, reprice or
  otherwise touch a live listing; existing *draft* SKUs are updated in place;
* ``vendor_id`` in the file is ignored — the vendor comes from the URL only;
* photos are pre-uploaded Cloudinary public ids: at most 8 per listing, must
  carry the configured folder prefix, and demo media is refused;
* apply is audited (``audit_log``) with vendor, counts and SKUs.

Two endpoints: ``/listing-pack/preview`` (writes nothing, not audited) and
``/listing-pack`` (writes drafts, audited). Permission is ``vendors.manage``
(admin/superadmin, plus rbac roles carrying that permission).

Commit semantics: the listing import is one batch; photo attachment is then
committed per row. A photo failure on one row is reported on that row and does
not lose the rest of the report; re-running the same pack is idempotent.
"""

from __future__ import annotations

import logging
import re
from typing import Annotated, Any

from app.core.admin_audit import AdminAuditedRoute, AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import SupabaseServiceClient, get_settings_dep, get_supabase_client
from app.errors import AppError
from app.routers.listing_images import MAX_IMAGES_PER_LISTING
from app.schemas.base import StrictModel
from app.services.ai_media.marker import is_illustration
from app.services.kyc.caps import load_vendor_cap_limits_by_id
from app.services.kyc.eligibility import resolve_vendor_eligibility
from app.services.listings.csv_import import (
    MAX_CSV_ROWS,
    REQUIRED_COLUMNS,
    import_listing_rows,
    preview_import_rows,
)
from app.services.listings.demo import is_demo_public_id
from app.settings import Settings
from fastapi import APIRouter, Depends
from pydantic import Field, field_validator

logger = logging.getLogger(__name__)

PHOTO_COLUMN = "photo_public_ids"
MAX_CELL_CHARS = 2000
ALLOWED_VENDOR_STATUSES = frozenset({"active", "pending_kyc"})
_PUBLIC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-./]{0,499}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

_DEPS = [Depends(enforce_registered_policy)]
apply_router = APIRouter(
    prefix="/admin/vendors",
    tags=["admin-vendor-pack"],
    dependencies=_DEPS,
    route_class=AdminAuditedRoute,
)
# Preview writes nothing, so it is deliberately not on the audited route class
# (which demands an audit row for every POST).
preview_router = APIRouter(prefix="/admin/vendors", tags=["admin-vendor-pack"], dependencies=_DEPS)
router = APIRouter()
router.include_router(apply_router)
router.include_router(preview_router)


class VendorPackRequest(StrictModel):
    """Listing CSV rows as string cells, plus optional ``photo_public_ids``
    (semicolon-separated Cloudinary public ids, first = main photo)."""

    rows: list[dict[str, str]] = Field(min_length=1, max_length=MAX_CSV_ROWS)

    @field_validator("rows", mode="before")
    @classmethod
    def _stringify_cells(cls, rows: Any) -> Any:
        """Accept JSON numbers (price_ngwee: 2500) as well as strings; booleans,
        nulls and nested values stay invalid so a typo never becomes a quantity."""
        if not isinstance(rows, list):
            return rows
        out: list[Any] = []
        for row in rows:
            if not isinstance(row, dict):
                out.append(row)
                continue
            out.append(
                {
                    k: str(v) if isinstance(v, int | float) and not isinstance(v, bool) else v
                    for k, v in row.items()
                }
            )
        return out

    @field_validator("rows")
    @classmethod
    def _cap_cells(cls, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        for row in rows:
            for key, value in row.items():
                if len(key) > 64 or len(value) > MAX_CELL_CHARS:
                    raise ValueError(f"cell too long (max {MAX_CELL_CHARS} characters)")
        return rows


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


_ERROR_PREFIX = "listings.import.errors."


def _missing_columns(row: dict[str, str]) -> list[str]:
    return sorted(c for c in REQUIRED_COLUMNS if not str(row.get(c, "")).strip())


def _readable(error: str, row: dict[str, str] | None = None) -> str:
    """``listings.import.errors.invalidMinimum`` -> ``invalid minimum`` (admin text).

    A ``missingField`` error names the empty required columns of the row so the
    admin can fix the CSV without guessing which field the message means.
    """
    if not error.startswith(_ERROR_PREFIX):
        return error
    words = re.sub(r"(?<!^)(?=[A-Z])", " ", error[len(_ERROR_PREFIX) :]).lower()
    missing = _missing_columns(row) if row is not None and error.endswith(".missingField") else []
    named = f" ({', '.join(missing)})" if missing else ""
    return f"{words}{named} (see the listing CSV template)"


def _parse_photos(raw: str | None, *, folder_prefix: str) -> tuple[list[str], list[str]]:
    ids: list[str] = []
    errors: list[str] = []
    prefix = folder_prefix.strip().strip("/")
    for part in (raw or "").split(";"):
        value = part.strip()
        if not value:
            continue
        if ".." in value or not _PUBLIC_ID.match(value):
            errors.append(f"photo_public_ids: invalid public id {value!r}")
        elif is_demo_public_id(value):
            errors.append(f"photo_public_ids: demo media is not allowed ({value!r})")
        elif is_illustration(value):
            errors.append(f"photo_public_ids: an AI illustration cannot be a photo ({value!r})")
        elif prefix and not value.startswith(prefix + "/"):
            errors.append(f"photo_public_ids: {value!r} is outside the {prefix}/ folder")
        elif value not in ids:
            ids.append(value)
    if len(ids) > MAX_IMAGES_PER_LISTING:
        errors.append(f"photo_public_ids: at most {MAX_IMAGES_PER_LISTING} photos per listing")
    return ids, errors


def _first(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else None


def _load_vendor(service: SupabaseServiceClient, vendor_id: str) -> dict[str, Any]:
    if not _UUID.match(vendor_id.lower()):
        raise AppError(code="validation_error", message="vendor_id must be a UUID", http_status=422)
    response = (
        service.client.table("vendors").select("*").eq("id", vendor_id).maybe_single().execute()
    )
    row = _first(getattr(response, "data", None))
    if row is None:
        raise AppError(code="not_found", message="Vendor not found", http_status=404)
    if str(row.get("status") or "").lower() not in ALLOWED_VENDOR_STATUSES:
        raise AppError(
            code="vendor_not_eligible",
            message="Listings can only be loaded for active or pending-KYC vendors",
            http_status=409,
            details={"vendor_id": vendor_id, "status": row.get("status")},
        )
    return row


def _existing_status_by_sku(service: SupabaseServiceClient, vendor_id: str) -> dict[str, str]:
    response = (
        service.client.table("vendor_listings")
        .select("sku, status")
        .eq("vendor_id", vendor_id)
        .execute()
    )
    data = response.data if isinstance(response.data, list) else []
    return {
        str(r["sku"]): str(r.get("status") or "")
        for r in data
        if isinstance(r, dict) and r.get("sku")
    }


def _prepare(
    rows: list[dict[str, str]],
    existing: dict[str, str],
    *,
    folder_prefix: str,
) -> tuple[list[dict[str, str]], list[list[str]], list[list[str]]]:
    """Return (clean rows, photo ids per row, blocking errors per row)."""
    clean: list[dict[str, str]] = []
    photos: list[list[str]] = []
    blocking: list[list[str]] = []
    for raw in rows:
        row = {k: v for k, v in raw.items() if k not in {PHOTO_COLUMN, "vendor_id"}}
        row["status"] = "draft"  # forced: vendor approves before anything is live
        ids, errs = _parse_photos(raw.get(PHOTO_COLUMN), folder_prefix=folder_prefix)
        sku = (raw.get("sku") or "").strip()
        current = existing.get(sku)
        if current is not None and current != "draft":
            errs.append(
                f"sku {sku!r} already exists as a {current} listing; "
                "the pack never changes a non-draft listing"
            )
        clean.append(row)
        photos.append(ids)
        blocking.append(errs)
    return clean, photos, blocking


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


def _build_context(
    vendor_id: str,
    body: VendorPackRequest,
    service: SupabaseServiceClient,
    settings: Settings,
) -> tuple[dict[str, Any], Any, bool, list[dict[str, str]], list[list[str]], list[list[str]]]:
    vendor = _load_vendor(service, vendor_id)
    limits = load_vendor_cap_limits_by_id(service, vendor_id, vendor_row=vendor)
    wholesale = resolve_vendor_eligibility(service, vendor_id, vendor_row=vendor).can_wholesale
    rows, photos, blocking = _prepare(
        body.rows,
        _existing_status_by_sku(service, vendor_id),
        folder_prefix=settings.cloudinary_folder_prefix,
    )
    return vendor, limits, wholesale, rows, photos, blocking


@preview_router.post("/{vendor_id}/listing-pack/preview", response_model=VendorPackResponse)
def preview_listing_pack(
    vendor_id: str,
    body: VendorPackRequest,
    _actor: Annotated[CurrentUser, Depends(require_role("admin", "superadmin"))],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> VendorPackResponse:
    """Dry run: validates every row and writes nothing."""
    _vendor, limits, wholesale, rows, _photos, blocking = _build_context(
        vendor_id, body, service, settings
    )
    preview = preview_import_rows(
        service.client, limits=limits, rows=rows, wholesale_eligible=wholesale
    )
    results: list[PackRowResult] = []
    for item, row, errs in zip(preview.rows, rows, blocking, strict=True):
        all_errors = [*(_readable(e, row) for e in item.errors), *errs]
        results.append(
            PackRowResult(row=item.row, sku=item.sku, ok=not all_errors, errors=all_errors)
        )
    return _response(vendor_id, results, applied=False)


@apply_router.post("/{vendor_id}/listing-pack", response_model=VendorPackResponse)
def apply_listing_pack(
    vendor_id: str,
    body: VendorPackRequest,
    _actor: Annotated[CurrentUser, Depends(require_role("admin", "superadmin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    service: Annotated[SupabaseServiceClient, Depends(get_supabase_client)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> VendorPackResponse:
    """Create/update DRAFT listings for the vendor (audited)."""
    _vendor, limits, wholesale, rows, photos, blocking = _build_context(
        vendor_id, body, service, settings
    )
    # Rows with any blocking error are not imported at all (no half-loaded listings).
    importable = [r for r, errs in zip(rows, blocking, strict=True) if not errs]
    summary = import_listing_rows(
        service.client,
        vendor_id=vendor_id,
        limits=limits,
        rows=importable,
        wholesale_eligible=wholesale,
    )
    outcome = iter(summary.rows)
    results: list[PackRowResult] = []
    for index, (row, errs) in enumerate(zip(rows, blocking, strict=True), start=1):
        if errs:
            results.append(PackRowResult(row=index, sku=row.get("sku"), ok=False, errors=errs))
            continue
        res = next(outcome)
        attached = 0
        errors = [_readable(e, row) for e in res.errors]
        ok = res.ok
        if res.ok and res.listing_id and photos[index - 1]:
            try:
                attached = _attach_photos(service, res.listing_id, photos[index - 1])
            except Exception:  # per-row commit: report it, keep the rest of the report
                logger.exception("vendor pack photo attach failed", extra={"vendor_id": vendor_id})
                ok = False
                errors.append("photos: attaching failed; listing was saved, re-run to retry")
        results.append(
            PackRowResult(
                row=index,
                sku=row.get("sku"),
                ok=ok,
                errors=errors,
                listing_id=res.listing_id,
                photos_attached=attached,
            )
        )
    response = _response(vendor_id, results, applied=True)
    recorder.record(
        action="vendor_listing_pack.apply",
        entity_type="vendor",
        entity_id=vendor_id,
        before=None,
        after={
            "total": response.total,
            "ok": response.ok,
            "rejected": response.rejected,
            "skus_ok": [r.sku for r in results if r.ok and r.sku],
            "skus_rejected": [r.sku for r in results if not r.ok and r.sku],
            "photos_attached": sum(r.photos_attached for r in results),
        },
    )
    return response


def _response(vendor_id: str, results: list[PackRowResult], *, applied: bool) -> VendorPackResponse:
    ok = sum(1 for r in results if r.ok)
    return VendorPackResponse(
        vendor_id=vendor_id,
        applied=applied,
        total=len(results),
        ok=ok,
        rejected=len(results) - ok,
        rows=results,
    )
