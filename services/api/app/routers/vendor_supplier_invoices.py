"""Private supplier invoice photo.

A shop that sells a real brand can photograph its supplier invoice. The photo
goes to the PRIVATE ``kyc-docs`` bucket under ``supplier-invoices/{vendor_id}/``.

Storage follows the shared rule in ``services/private_documents``: the server
names the file, a shop can only hand in a file it uploaded into its own folder,
and a link to the picture lasts a few minutes.

Who can see what:

- The shop gets a receipt only: "received" and a date. It never gets the file
  path or a link to the picture back.
- Only a full admin (``admin`` or ``superadmin``) can open the picture. Staff
  with delegated ``rbac_*`` permissions cannot, even though they may use other
  admin screens.
- Every open writes an ``audit_log`` row BEFORE the short-lived link is made,
  so a view can never happen without a record.

Upload is behind the ``supplier_invoice_upload`` flag (default OFF, fail
closed). Opening an already stored invoice does not need the flag.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.media.authz import VendorScope, require_vendor_scope
from app.routers.admin_base import router as admin_router
from app.schemas.base import StrictModel
from app.services.coupons.store import flag_enabled
from app.services.kyc.document_evidence import KYC_DOCS_BUCKET
from app.services.private_documents import (
    DOCUMENT_LINK_TTL_SECONDS,
    MAX_DOCUMENT_BYTES,
    PrivateDocumentKind,
    require_own_document_path,
    require_stored_document,
    sign_document_link,
    sign_document_upload,
)
from fastapi import APIRouter, Depends, Response
from pydantic import Field

SUPPLIER_INVOICE_FLAG = "supplier_invoice_upload"
SUPPLIER_INVOICE_DOCUMENT = PrivateDocumentKind(
    bucket=KYC_DOCS_BUCKET, folder="supplier-invoices", name="invoice"
)

router = APIRouter(
    tags=["vendor-supplier-invoices"], dependencies=[Depends(enforce_registered_policy)]
)
supplier_invoices_admin_router = APIRouter(
    prefix="/supplier-invoices", tags=["admin-supplier-invoices"]
)


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class SupplierInvoiceSignRequest(StrictModel):
    file_size_bytes: int = Field(ge=1)


class SupplierInvoiceSignResponse(StrictModel):
    bucket: str
    path: str
    token: str
    signed_url: str


class SupplierInvoiceCreateRequest(StrictModel):
    storage_path: str = Field(min_length=1, max_length=200)
    brand_note: str | None = Field(default=None, max_length=200)


class SupplierInvoiceReceipt(StrictModel):
    """All a shop ever sees: that it arrived, and when. No path, no link."""

    id: str
    status: Literal["received"]
    received_at: str


class SupplierInvoiceReceiptList(StrictModel):
    items: list[SupplierInvoiceReceipt]


class AdminSupplierInvoiceItem(SupplierInvoiceReceipt):
    vendor_id: str
    brand_note: str | None


class AdminSupplierInvoiceList(StrictModel):
    items: list[AdminSupplierInvoiceItem]


class SupplierInvoiceViewResponse(StrictModel):
    signed_url: str
    expires_in_seconds: int


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return [data]
    return [row for row in (data or []) if isinstance(row, dict)]


def _receipt(row: dict[str, Any]) -> SupplierInvoiceReceipt:
    return SupplierInvoiceReceipt(
        id=str(row["id"]), status="received", received_at=str(row.get("created_at") or "")
    )


def _require_upload_on(service_client: _ServiceRoleClient) -> None:
    if not flag_enabled(service_client, SUPPLIER_INVOICE_FLAG):
        raise AppError(
            code="pilot.coming_soon",
            message="Supplier invoice upload is not switched on yet",
            http_status=403,
            details={"flag": SUPPLIER_INVOICE_FLAG},
        )


def _require_full_admin(user: CurrentUser) -> None:
    if not user.roles.intersection({"admin", "superadmin"}):
        raise AppError(
            code="forbidden",
            message="Only a full admin can open supplier invoices",
            http_status=403,
        )


@router.post("/vendor/supplier-invoices/sign", response_model=SupplierInvoiceSignResponse)
def sign_supplier_invoice_upload(
    body: SupplierInvoiceSignRequest,
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> SupplierInvoiceSignResponse:
    _require_upload_on(service_client)
    if body.file_size_bytes > MAX_DOCUMENT_BYTES:
        raise AppError(
            code="file_too_large",
            message="The photo is bigger than the allowed size",
            http_status=400,
            details={"max_bytes": MAX_DOCUMENT_BYTES},
        )
    # The server names the file, inside this shop's own folder.
    signed = sign_document_upload(
        service_client, SUPPLIER_INVOICE_DOCUMENT, vendor_id=scope.vendor_id
    )
    fields = {
        "bucket": signed.bucket,
        "path": signed.path,
        "token": signed.token,
        "signed_url": str(signed.signed_url),
    }
    return SupplierInvoiceSignResponse(**fields)


@router.post("/vendor/supplier-invoices", response_model=SupplierInvoiceReceipt, status_code=201)
def register_supplier_invoice(
    body: SupplierInvoiceCreateRequest,
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> SupplierInvoiceReceipt:
    _require_upload_on(service_client)
    # Only a file this shop uploaded into its own folder, and really stored.
    require_stored_document(
        service_client,
        SUPPLIER_INVOICE_DOCUMENT,
        vendor_id=scope.vendor_id,
        path=body.storage_path,
    )
    note = (body.brand_note or "").strip() or None
    try:
        response = (
            service_client.client.table("vendor_supplier_invoices")
            .insert(
                {
                    "vendor_id": scope.vendor_id,
                    "storage_path": body.storage_path,
                    "brand_note": note,
                }
            )
            .execute()
        )
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "unique" in str(exc).lower():
            raise AppError(
                code="conflict", message="That invoice was already added", http_status=409
            ) from exc
        raise
    rows = _rows(response)
    if not rows:
        raise AppError(
            code="supplier_invoice.store_failed",
            message="Could not save the invoice",
            http_status=500,
        )
    return _receipt(rows[0])


@router.get("/vendor/supplier-invoices", response_model=SupplierInvoiceReceiptList)
def list_own_supplier_invoices(
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> SupplierInvoiceReceiptList:
    response = (
        service_client.client.table("vendor_supplier_invoices")
        .select("id, status, created_at")
        .eq("vendor_id", scope.vendor_id)
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    return SupplierInvoiceReceiptList(items=[_receipt(row) for row in _rows(response)])


@supplier_invoices_admin_router.get("", response_model=AdminSupplierInvoiceList)
def list_supplier_invoices_for_admin(
    vendor_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> AdminSupplierInvoiceList:
    _require_full_admin(current_user)
    response = (
        service_client.client.table("vendor_supplier_invoices")
        .select("id, vendor_id, status, brand_note, created_at")
        .eq("vendor_id", str(vendor_id))
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    return AdminSupplierInvoiceList(
        items=[
            AdminSupplierInvoiceItem(
                **_receipt(row).model_dump(),
                vendor_id=str(row["vendor_id"]),
                brand_note=row.get("brand_note"),
            )
            for row in _rows(response)
        ]
    )


@supplier_invoices_admin_router.post(
    "/{invoice_id}/view", response_model=SupplierInvoiceViewResponse
)
def view_supplier_invoice(
    invoice_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    response: Response,
) -> SupplierInvoiceViewResponse:
    _require_full_admin(current_user)
    found = (
        service_client.client.table("vendor_supplier_invoices")
        .select("id, vendor_id, storage_path")
        .eq("id", str(invoice_id))
        .maybe_single()
        .execute()
    )
    rows = _rows(found)
    if not rows:
        raise AppError(code="not_found", message="Supplier invoice not found", http_status=404)
    row = rows[0]
    vendor_id = str(row["vendor_id"])
    path = str(row["storage_path"])
    # Check the stored path again, record the view, and only then make the link.
    require_own_document_path(SUPPLIER_INVOICE_DOCUMENT, vendor_id=vendor_id, path=path)
    recorder.record(
        action="admin.supplier_invoice.view",
        entity_type="vendor_supplier_invoice",
        entity_id=str(invoice_id),
        before=None,
        after={"vendor_id": vendor_id, "viewed": True},
    )
    link = sign_document_link(
        service_client, SUPPLIER_INVOICE_DOCUMENT, vendor_id=vendor_id, path=path
    )
    response.headers["Cache-Control"] = "no-store"
    return SupplierInvoiceViewResponse(
        signed_url=link.signed_url, expires_in_seconds=DOCUMENT_LINK_TTL_SECONDS
    )


admin_router.include_router(supplier_invoices_admin_router)
