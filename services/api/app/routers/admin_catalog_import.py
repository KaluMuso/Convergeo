"""Admin catalog CSV import (canonical products only: no price, no stock, no images).

Admin/superadmin only (not moderators). Flow: POST /preview validates and writes nothing;
POST /commit re-validates the same CSV and inserts every row as an active canonical product
in one batch (all rows or none), writes one audit row per product plus one for the batch;
POST /batches/{batch_id}/undo removes a batch's products that no listing references yet.
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated, Any, Protocol

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.routers.admin_products import pg_trgm_similarity
from app.services import catalog_import as svc
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/catalog-import", tags=["admin-catalog-import"])

COMMIT_ACTION = "admin.catalog_import.commit"
UNDO_ACTION = "admin.catalog_import.undo"
PRODUCT_ACTION = "admin.catalog_import.product_created"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class CatalogImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    csv_text: str = Field(min_length=1, max_length=svc.MAX_CSV_BYTES)


class CatalogImportCommitRequest(CatalogImportRequest):
    acknowledge_near_duplicates: bool = False


class RowOut(BaseModel):
    row: int
    ok: bool
    name: str
    brand: str | None
    category_slug: str
    slug: str
    spec: dict[str, str]
    errors: list[str]
    warnings: list[dict[str, Any]]


class PreviewOut(BaseModel):
    ok: bool
    total: int
    valid: int
    invalid: int
    near_duplicates: int
    rows: list[RowOut]


class CommitOut(BaseModel):
    batch_id: str
    created: int
    product_ids: list[str]


class UndoOut(BaseModel):
    batch_id: str
    removed: int
    skipped_in_use: list[str]


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _table(service_client: ServiceRoleClient, name: str) -> Any:
    return service_client.client.table(name)


def _load_context(
    service_client: ServiceRoleClient,
) -> tuple[dict[str, svc.CategoryInfo], list[svc.ExistingProduct]]:
    categories = {
        str(r["slug"]).lower(): svc.CategoryInfo(
            id=str(r["id"]), slug=str(r["slug"]), prohibited=bool(r.get("prohibited"))
        )
        for r in _rows(
            _table(service_client, "categories").select("id, slug, prohibited").execute()
        )
    }
    existing = [
        svc.ExistingProduct(
            id=str(r["id"]),
            name=str(r.get("name") or ""),
            slug=str(r.get("slug") or ""),
            brand=str(r["brand"]) if r.get("brand") else None,
            category_id=str(r.get("category_id") or ""),
        )
        for r in _rows(
            _table(service_client, "products")
            .select("id, name, slug, brand, category_id, status")
            .in_("status", ["pending_moderation", "active"])
            .execute()
        )
    ]
    return categories, existing


def _validate(service_client: ServiceRoleClient, csv_text: str) -> list[svc.RowResult]:
    try:
        rows = svc.parse_csv(csv_text)
    except svc.CatalogImportFileError as exc:
        raise AppError(
            code="catalog_import_invalid_file",
            message=exc.code,
            http_status=422,
            details=exc.details,
        ) from exc
    categories, existing = _load_context(service_client)
    return svc.validate_rows(
        rows, categories=categories, existing=existing, similarity=pg_trgm_similarity
    )


def _preview_out(results: list[svc.RowResult]) -> PreviewOut:
    invalid = sum(1 for r in results if not r.ok)
    return PreviewOut(
        ok=invalid == 0,
        total=len(results),
        valid=len(results) - invalid,
        invalid=invalid,
        near_duplicates=sum(1 for r in results if r.warnings),
        rows=[
            RowOut(
                row=r.row,
                ok=r.ok,
                name=r.name,
                brand=r.brand,
                category_slug=r.category_slug,
                slug=r.slug,
                spec=r.spec,
                errors=r.errors,
                warnings=r.warnings,
            )
            for r in results
        ],
    )


@router.post("/preview", response_model=PreviewOut)
def preview_catalog_import(
    body: CatalogImportRequest,
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> PreviewOut:
    results = _validate(service_client, body.csv_text)
    out = _preview_out(results)
    # Read-only, but the shared admin router audits every POST; record the dry run.
    recorder.record(
        action="admin.catalog_import.preview",
        entity_type="catalog_import_batch",
        entity_id=None,
        before=None,
        after={"total": out.total, "valid": out.valid, "invalid": out.invalid},
    )
    return out


@router.post("/commit", response_model=CommitOut)
def commit_catalog_import(
    body: CatalogImportCommitRequest,
    admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CommitOut:
    results = _validate(service_client, body.csv_text)
    invalid = [r.row for r in results if not r.ok]
    if invalid:
        raise AppError(
            code="catalog_import_has_errors",
            message="Fix the rows with errors before importing",
            http_status=422,
            details={"rows": invalid},
        )
    flagged = [r.row for r in results if r.warnings]
    if flagged and not body.acknowledge_near_duplicates:
        raise AppError(
            code="catalog_import_near_duplicates",
            message="Some rows look like existing products; acknowledge to import anyway",
            http_status=409,
            details={"rows": flagged},
        )

    batch_id = str(uuid.uuid4())
    product_rows = [
        {
            "id": str(uuid.uuid4()),
            "name": r.name,
            "slug": r.slug,
            "brand": r.brand,
            "description": r.description,
            "spec": r.spec,
            "category_id": r.category_id,
            "aliases": r.aliases,
            "status": "active",
        }
        for r in results
    ]
    product_ids = [str(p["id"]) for p in product_rows]
    inserted = _rows(_table(service_client, "products").insert(product_rows).execute())
    if len(inserted) != len(product_rows):
        # All-or-nothing: remove whatever landed, then fail.
        _table(service_client, "products").delete().in_("id", product_ids).execute()
        raise AppError(
            code="catalog_import_failed",
            message="Import failed; nothing was added",
            http_status=500,
        )
    try:
        audit_rows = [
            {
                "actor": admin.id,
                "action": PRODUCT_ACTION,
                "entity_type": "product",
                "entity_id": p["id"],
                "before": None,
                "after": {
                    "batch_id": batch_id,
                    "name": p["name"],
                    "slug": p["slug"],
                    "source_vendor": r.source_vendor,
                },
            }
            for p, r in zip(product_rows, results, strict=True)
        ]
        _table(service_client, "audit_log").insert(audit_rows).execute()
        recorder.record(
            action=COMMIT_ACTION,
            entity_type="catalog_import_batch",
            entity_id=batch_id,
            before=None,
            after={"batch_id": batch_id, "product_ids": product_ids, "count": len(product_ids)},
        )
    except Exception:
        logger.exception("catalog import audit failed; rolling back batch %s", batch_id)
        _table(service_client, "products").delete().in_("id", product_ids).execute()
        raise
    return CommitOut(batch_id=batch_id, created=len(product_ids), product_ids=product_ids)


@router.post("/batches/{batch_id}/undo", response_model=UndoOut)
def undo_catalog_import(
    batch_id: uuid.UUID,
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> UndoOut:
    batch = str(batch_id)
    audit = _table(service_client, "audit_log")
    committed = _rows(
        audit.select("id, after").eq("action", COMMIT_ACTION).eq("entity_id", batch).execute()
    )
    if not committed:
        raise AppError(
            code="catalog_import_batch_not_found", message="Unknown batch", http_status=404
        )
    undone = _rows(
        _table(service_client, "audit_log")
        .select("id")
        .eq("action", UNDO_ACTION)
        .eq("entity_id", batch)
        .execute()
    )
    if undone:
        raise AppError(
            code="catalog_import_already_undone", message="Batch already undone", http_status=409
        )
    after = committed[0].get("after")
    product_ids = (
        [str(p) for p in (after or {}).get("product_ids", [])] if isinstance(after, dict) else []
    )
    in_use = {
        str(r["product_id"])
        for r in _rows(
            _table(service_client, "vendor_listings")
            .select("product_id")
            .in_("product_id", product_ids)
            .execute()
        )
    }
    removable = [p for p in product_ids if p not in in_use]
    if removable:
        _table(service_client, "products").delete().in_("id", removable).execute()
    recorder.record(
        action=UNDO_ACTION,
        entity_type="catalog_import_batch",
        entity_id=batch,
        before={"product_ids": product_ids},
        after={"removed": removable, "skipped_in_use": sorted(in_use)},
    )
    return UndoOut(batch_id=batch, removed=len(removable), skipped_in_use=sorted(in_use))


admin_router.include_router(router)
