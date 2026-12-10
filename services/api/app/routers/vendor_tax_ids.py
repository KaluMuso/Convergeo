"""Vendor ZRA tax identifiers: shop TPIN and per-order Smart Invoice number.

* ``GET/PUT /vendor/profile/tpin``: the vendor's own 10-digit ZRA TPIN on their legal entity
  (``vendor_businesses.tpin``). Printed on the customer's payment receipt.
* ``GET/PUT /vendor/orders/{order_id}/smart-invoice-no``: optional number of the ZRA Smart
  Invoice the SELLER issued for that order (``orders.seller_smart_invoice_no``).

Neither is a state change or money movement, so no guarded transition is involved. Writes use
the service-role client after an ownership check; every change is audit-logged by a database
trigger (migration 20261210000000). Until that migration is pushed the columns do not exist:
reads and writes then answer 503 ``vendor.taxIds.errors.unavailable`` and receipt issuing
(``invoicing.issue.load_seller_tax_ids``) simply falls back to "TPIN not yet provided".
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.vendor_orders import (
    _assert_vendor_owns_order,
    _is_paid_order,
    _load_order_row,
)
from app.routers.vendor_profile import require_vendor_owner
from app.schemas.base import StrictModel
from fastapi import APIRouter, Depends
from pydantic import field_validator

router = APIRouter(
    tags=["vendor-tax-ids"],
    dependencies=[Depends(enforce_registered_policy)],
)

TPIN_RE = re.compile(r"^[0-9]{10}$")
SMART_NO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ./_-]{0,63}$")


def normalize_tpin(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = "".join(value.split())
    if cleaned == "":
        return None
    if not TPIN_RE.fullmatch(cleaned):
        raise ValueError("TPIN must be exactly 10 digits")
    return cleaned


class TpinOut(StrictModel):
    tpin: str | None
    tpin_verified_at: str | None


class TpinUpdate(StrictModel):
    #: 10 digits; ``null`` or ``""`` clears it.
    tpin: str | None = None

    @field_validator("tpin")
    @classmethod
    def clean_tpin(cls, value: str | None) -> str | None:
        return normalize_tpin(value)


class SmartInvoiceNoOut(StrictModel):
    order_id: str
    seller_smart_invoice_no: str | None
    seller_smart_invoice_no_set_at: str | None


class SmartInvoiceNoUpdate(StrictModel):
    #: ``null`` or ``""`` clears it.
    seller_smart_invoice_no: str | None = None

    @field_validator("seller_smart_invoice_no")
    @classmethod
    def clean_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if cleaned == "":
            return None
        if not SMART_NO_RE.fullmatch(cleaned):
            raise ValueError("Smart Invoice no. may use letters, digits, space and . / _ -")
        return cleaned


def _unavailable() -> AppError:
    return AppError(
        code="service_unavailable",
        message="Tax identifiers are not available yet",
        http_status=503,
        details={"message_key": "vendor.taxIds.errors.unavailable"},
    )


def is_unique_violation(exc: Exception) -> bool:
    text = str(exc).lower()
    return "23505" in text or "duplicate key" in text or "vendor_businesses_tpin_key" in text


def find_tpin_holder(client: Any, tpin: str, *, exclude_business_id: str) -> str | None:
    """Id of ANOTHER business that already holds ``tpin`` (None when free)."""
    try:
        response = client.table("vendor_businesses").select("id").eq("tpin", tpin).execute()
    except Exception as exc:
        raise _unavailable() from exc
    data = getattr(response, "data", None)
    for row in data if isinstance(data, list) else []:
        if isinstance(row, dict) and str(row.get("id")) != exclude_business_id:
            return str(row["id"])
    return None


def tpin_taken_error() -> AppError:
    """409 that never says who holds the TPIN."""
    return AppError(
        code="conflict",
        message="This TPIN is already registered to another business",
        http_status=409,
        details={"message_key": "vendor.taxIds.errors.tpinTaken"},
    )


def _row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        data = data[0] if data else None
    return data if isinstance(data, dict) else None


def _owned_business_id(client: Any, vendor: dict[str, Any], user_id: str) -> str:
    """The legal entity of the caller's shop; the caller must be that entity's owner."""
    vendor_row = _row(
        client.table("vendors").select("id, business_id").eq("id", str(vendor["id"])).execute()
    )
    business_id = vendor_row.get("business_id") if vendor_row else None
    if not business_id:
        raise AppError(
            code="forbidden",
            message="This shop has no business profile yet",
            http_status=403,
            details={"message_key": "vendor.taxIds.errors.noBusiness"},
        )
    business = _row(
        client.table("vendor_businesses")
        .select("id, owner_user_id")
        .eq("id", str(business_id))
        .execute()
    )
    if not business or str(business.get("owner_user_id")) != user_id:
        raise AppError(
            code="forbidden",
            message="Only the business owner can change the TPIN",
            http_status=403,
            details={"message_key": "vendor.taxIds.errors.notOwner"},
        )
    return str(business_id)


def _load_tpin(client: Any, business_id: str) -> TpinOut:
    try:
        row = _row(
            client.table("vendor_businesses")
            .select("tpin, tpin_verified_at")
            .eq("id", business_id)
            .execute()
        )
    except Exception as exc:  # column missing before the migration is pushed
        raise _unavailable() from exc
    row = row or {}
    verified = row.get("tpin_verified_at")
    return TpinOut(
        tpin=str(row["tpin"]) if row.get("tpin") else None,
        tpin_verified_at=str(verified) if verified else None,
    )


@router.get("/vendor/profile/tpin", response_model=TpinOut)
def get_tpin(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    vendor: Annotated[dict[str, Any], Depends(require_vendor_owner)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> TpinOut:
    client: Any = service_client.client
    return _load_tpin(client, _owned_business_id(client, vendor, current_user.id))


@router.put("/vendor/profile/tpin", response_model=TpinOut)
def put_tpin(
    body: TpinUpdate,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    vendor: Annotated[dict[str, Any], Depends(require_vendor_owner)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> TpinOut:
    client: Any = service_client.client
    business_id = _owned_business_id(client, vendor, current_user.id)
    before = _load_tpin(client, business_id)
    if before.tpin == body.tpin:
        return before
    if body.tpin is not None and find_tpin_holder(
        client, body.tpin, exclude_business_id=business_id
    ):
        raise tpin_taken_error()
    # A changed TPIN is no longer verified (verification is a separate admin step).
    try:
        client.table("vendor_businesses").update({"tpin": body.tpin, "tpin_verified_at": None}).eq(
            "id", business_id
        ).execute()
    except Exception as exc:
        if is_unique_violation(exc):  # lost a race with another business
            raise tpin_taken_error() from exc
        raise _unavailable() from exc
    return TpinOut(tpin=body.tpin, tpin_verified_at=None)


def _load_smart_no(client: Any, order_id: str) -> SmartInvoiceNoOut:
    try:
        row = _row(
            client.table("orders")
            .select("seller_smart_invoice_no, seller_smart_invoice_no_set_at")
            .eq("id", order_id)
            .execute()
        )
    except Exception as exc:  # column missing before the migration is pushed
        raise _unavailable() from exc
    row = row or {}
    set_at = row.get("seller_smart_invoice_no_set_at")
    return SmartInvoiceNoOut(
        order_id=order_id,
        seller_smart_invoice_no=(
            str(row["seller_smart_invoice_no"]) if row.get("seller_smart_invoice_no") else None
        ),
        seller_smart_invoice_no_set_at=str(set_at) if set_at else None,
    )


def _owned_order(service_client: Any, vendor: dict[str, Any], order_id: str) -> dict[str, Any]:
    order_row = _load_order_row(service_client, order_id)
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    return order_row


@router.get("/vendor/orders/{order_id}/smart-invoice-no", response_model=SmartInvoiceNoOut)
def get_smart_invoice_no(
    order_id: str,
    vendor: Annotated[dict[str, Any], Depends(require_vendor_owner)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> SmartInvoiceNoOut:
    _owned_order(service_client, vendor, order_id)
    return _load_smart_no(service_client.client, order_id)


@router.put("/vendor/orders/{order_id}/smart-invoice-no", response_model=SmartInvoiceNoOut)
def put_smart_invoice_no(
    order_id: str,
    body: SmartInvoiceNoUpdate,
    vendor: Annotated[dict[str, Any], Depends(require_vendor_owner)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> SmartInvoiceNoOut:
    order_row = _owned_order(service_client, vendor, order_id)
    if str(order_row.get("status")) == "cancelled" or not (
        bool(order_row.get("cod")) or _is_paid_order(service_client, order_row)
    ):
        raise AppError(
            code="conflict",
            message="A Smart Invoice no. can only be added to a paid or pay-on-delivery order",
            http_status=409,
            details={"message_key": "vendor.taxIds.errors.orderNotPaid"},
        )
    client: Any = service_client.client
    before = _load_smart_no(client, order_id)
    if before.seller_smart_invoice_no == body.seller_smart_invoice_no:
        return before
    set_at = datetime.now(tz=UTC).isoformat() if body.seller_smart_invoice_no else None
    try:
        client.table("orders").update(
            {
                "seller_smart_invoice_no": body.seller_smart_invoice_no,
                "seller_smart_invoice_no_set_at": set_at,
            }
        ).eq("id", order_id).execute()
    except Exception as exc:
        raise _unavailable() from exc
    return SmartInvoiceNoOut(
        order_id=order_id,
        seller_smart_invoice_no=body.seller_smart_invoice_no,
        seller_smart_invoice_no_set_at=set_at,
    )
