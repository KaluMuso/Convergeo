from __future__ import annotations

import importlib
import re
from datetime import datetime
from typing import Annotated, Any, Literal, Protocol, cast
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.admin_pii import can_view_full_phone, mask_phone_last4, phone_ilike_pattern
from app.core.auth import CurrentUser, get_current_user, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.coupons.store import require_flag
from app.services.dispatch.state import ACTIVE_STATUSES
from app.services.order_item_titles import display_title, resolve_missing_titles
from app.services.orders.admin_lists import (
    find_orders_by_number,
    load_order_totals,
    order_number_range,
)
from app.services.orders.state import (
    ActorRole,
    OrderEvent,
    OrderTransitionError,
    transition_order,
)
from app.services.rfq.payment_obligations import ServiceObligationOut, list_service_obligations
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(r"^\+?[0-9]{7,15}$")
_ORDER_STATUSES = frozenset(
    {
        "placed",
        "confirmed",
        "processing",
        "ready",
        "shipped",
        "delivered",
        "completed",
        "cancelled",
    }
)
MANUAL_ESCROW_CONFIRMATION_PHRASE = "MANUAL ESCROW"
MAX_SEARCH_LEN = 120
RECENT_PAGE = 50

Courier = Literal["yango", "indrive", "other"]
EscrowOperation = Literal["hold", "release"]


class ServiceRoleClient(Protocol):
    client: Any


orders_router = APIRouter(prefix="/orders", tags=["admin-orders"])


class OrderSearchItem(BaseModel):
    id: UUID
    status: str
    fulfilment: str
    vendor_id: UUID
    vendor_display_name: str
    vendor_slug: str
    customer_id: UUID
    customer_phone: str | None
    customer_display_name: str | None = None
    total_ngwee: int = 0
    created_at: datetime


class OrderItemOut(BaseModel):
    id: UUID
    item_kind: str
    qty: int
    unit_price_ngwee: int
    title_snapshot: str | None


class PaymentOut(BaseModel):
    id: UUID
    rail: str
    amount_ngwee: int
    status: str
    lenco_reference: str
    created_at: datetime


class LedgerPostingOut(BaseModel):
    id: UUID
    account_id: UUID
    amount_ngwee: int


class LedgerTransactionOut(BaseModel):
    id: UUID
    kind: str
    created_at: datetime
    postings: list[LedgerPostingOut]


class TimelineEventOut(BaseModel):
    id: UUID
    actor: UUID | None
    from_status: str | None
    to_status: str | None
    note: str | None
    created_at: datetime


class CodBookingOut(BaseModel):
    """Whether a confirmed cash collection is fully booked (``complete``) or needs finishing.

    ``none``: a delivered cash order whose cash is not booked yet. ``collected_by`` says who
    took it, ``blocked_reason`` why it cannot be booked now (``None``: it can).
    """

    state: str
    missing: list[str] = []
    collected_by: str | None = None
    blocked_reason: str | None = None


class OrderDetailOut(BaseModel):
    id: UUID
    status: str
    fulfilment: str
    cod: bool
    cod_phone_confirmed_at: datetime | None = None
    cod_phone_confirmed_by: UUID | None = None
    delivery_fee_ngwee: int
    checkout_group_id: UUID
    vendor_id: UUID
    vendor_display_name: str
    vendor_slug: str
    customer_id: UUID
    customer_phone: str | None
    # True when customer_phone is the number typed at checkout (the profile has none).
    customer_phone_unverified: bool = False
    # Cash orders only, and only for admins who may confirm the phone: the number typed at
    # checkout. Not verified; it may differ from the profile number above.
    checkout_contact_phone: str | None = None
    customer_display_name: str | None
    created_at: datetime
    items: list[OrderItemOut]
    payments: list[PaymentOut]
    ledger: list[LedgerTransactionOut]
    timeline: list[TimelineEventOut]
    service_obligations: list[ServiceObligationOut] = []
    cod_booking: CodBookingOut | None = None


class DispatchRequest(BaseModel):
    courier: Courier
    courier_other: str | None = Field(default=None, max_length=80)
    tracking_note: str = Field(min_length=1, max_length=500)
    event: OrderEvent

    @model_validator(mode="after")
    def require_other_label(self) -> DispatchRequest:
        if self.courier == "other" and not (self.courier_other and self.courier_other.strip()):
            raise ValueError("courier_other is required when courier is other")
        return self


class InterventionRequest(BaseModel):
    event: OrderEvent
    reason: str = Field(min_length=1, max_length=2000)
    refund_path: bool = False
    # Admin ticks this when a shipped order's goods are physically back with the shop
    # (a refused cash order, for example): the cancel then puts the stock back (#2013).
    goods_returned: bool = False

    @model_validator(mode="after")
    def _goods_returned_only_on_cancel(self) -> InterventionRequest:
        if self.goods_returned and self.event != OrderEvent.CANCEL:
            raise ValueError("goods_returned applies only to a cancellation")
        return self


# K10,000,000 in ngwee: a sanity ceiling on a single manual escrow posting.
MAX_ESCROW_AMOUNT_NGWEE = 1_000_000_000


class EscrowRequest(BaseModel):
    operation: EscrowOperation
    amount_ngwee: int = Field(gt=0, le=MAX_ESCROW_AMOUNT_NGWEE)
    reason: str = Field(min_length=1, max_length=2000)
    confirmation_phrase: str = Field(min_length=1, max_length=200)


class DispatchResponse(BaseModel):
    order_id: UUID
    from_status: str
    to_status: str
    event: str
    timeline_event_id: str | None


class InterventionResponse(BaseModel):
    order_id: UUID
    from_status: str
    to_status: str
    event: str


class EscrowResponse(BaseModel):
    order_id: UUID
    operation: EscrowOperation
    transaction_id: str
    amount_ngwee: int
    manual: bool
    balance_sum_ngwee: int


class ManualLedgerPosting(BaseModel):
    account_kind: str
    amount_ngwee: int


class ManualLedgerResult(BaseModel):
    transaction_id: str
    template: str
    manual: bool
    postings: list[ManualLedgerPosting]

    @property
    def balance_sum_ngwee(self) -> int:
        return sum(posting.amount_ngwee for posting in self.postings)


def _table(client: ServiceRoleClient, name: str) -> Any:
    return client.client.table(name)


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized)
    raise AppError(
        code="internal_error",
        message=f"Invalid timestamp in {value!r}",
        http_status=500,
    )


def _sanitize_search(value: str, *, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise AppError(
            code="validation_error",
            message=f"{field} cannot be empty",
            http_status=422,
        )
    if len(cleaned) > MAX_SEARCH_LEN:
        raise AppError(
            code="validation_error",
            message=f"{field} is too long",
            http_status=422,
            details={"max_length": MAX_SEARCH_LEN},
        )
    if any(char in cleaned for char in ("%", "_", "\\", ";", "--")):
        raise AppError(
            code="validation_error",
            message=f"Invalid characters in {field}",
            http_status=422,
        )
    return cleaned


def _validate_order_id(order_id: str) -> str:
    cleaned = _sanitize_search(order_id, field="order_id")
    if not _UUID_RE.match(cleaned):
        raise AppError(
            code="validation_error",
            message="order_id must be an order number or a full order id",
            http_status=422,
        )
    return cleaned


def _validate_status(status: str) -> str:
    cleaned = _sanitize_search(status, field="status").lower()
    if cleaned not in _ORDER_STATUSES:
        raise AppError(
            code="validation_error",
            message="Invalid order status",
            http_status=422,
            details={"allowed": sorted(_ORDER_STATUSES)},
        )
    return cleaned


def _validate_phone(phone: str) -> str:
    cleaned = _sanitize_search(phone, field="phone")
    digits = re.sub(r"[\s\-()]", "", cleaned)
    if not _PHONE_RE.match(digits):
        raise AppError(
            code="validation_error",
            message="phone must be 7–15 digits, optional leading +",
            http_status=422,
        )
    return digits


def _load_vendor_map(client: ServiceRoleClient, vendor_ids: set[str]) -> dict[str, dict[str, Any]]:
    if not vendor_ids:
        return {}
    response = (
        _table(client, "vendors")
        .select("id, display_name, slug")
        .in_("id", sorted(vendor_ids))
        .execute()
    )
    rows = response.data or []
    return {str(row["id"]): row for row in rows}


def _load_profile_map(client: ServiceRoleClient, user_ids: set[str]) -> dict[str, dict[str, Any]]:
    if not user_ids:
        return {}
    response = (
        _table(client, "profiles")
        .select("id, phone, display_name")
        .in_("id", sorted(user_ids))
        .execute()
    )
    rows = response.data or []
    return {str(row["id"]): row for row in rows}


def _order_to_search_item(
    row: dict[str, Any],
    *,
    vendors: dict[str, dict[str, Any]],
    profiles: dict[str, dict[str, Any]],
    totals: dict[str, int],
) -> OrderSearchItem:
    vendor = vendors.get(str(row["vendor_id"]), {})
    profile = profiles.get(str(row["customer_id"]), {})
    return OrderSearchItem(
        total_ngwee=totals.get(str(row["id"]), 0),
        customer_display_name=profile.get("display_name") or None,
        id=row["id"],
        status=row["status"],
        fulfilment=row["fulfilment"],
        vendor_id=row["vendor_id"],
        vendor_display_name=vendor.get("display_name") or "—",
        vendor_slug=vendor.get("slug") or "—",
        customer_id=row["customer_id"],
        customer_phone=profile.get("phone"),
        created_at=_parse_timestamp(row["created_at"]),
    )


def _search_orders(
    client: ServiceRoleClient,
    *,
    order_id: str | None = None,
    phone: str | None = None,
    vendor: str | None = None,
    status: str | None = None,
    q: str | None = None,
    before: datetime | None = None,
    before_id: str | None = None,
    limit: int = RECENT_PAGE,
    full_phone: bool = True,
) -> list[OrderSearchItem]:
    order_rows: list[dict[str, Any]] = []

    if not any((order_id, phone, vendor, status, q)):
        query = _table(client, "orders").select("*")
        if before is not None:
            before_iso = before.isoformat()
            if before_id is not None:
                query = query.or_(
                    f"created_at.lt.{before_iso},and(created_at.eq.{before_iso},id.lt.{before_id})"
                )
            else:
                query = query.lt("created_at", before_iso)
        response = (
            query.order("created_at", desc=True).order("id", desc=True).limit(limit).execute()
        )
        order_rows = list(response.data or [])
    elif order_id:
        if order_number_range(order_id) is not None:
            order_rows = find_orders_by_number(client.client, order_id)
        else:
            validated_id = _validate_order_id(order_id)
            response = (
                _table(client, "orders").select("*").eq("id", validated_id).limit(1).execute()
            )
            order_rows = list(response.data or [])
    elif q:
        general = _sanitize_search(q, field="q")
        if _UUID_RE.match(general):
            response = _table(client, "orders").select("*").eq("id", general).limit(20).execute()
            order_rows = list(response.data or [])
        elif general.lower() in _ORDER_STATUSES:
            response = (
                _table(client, "orders")
                .select("*")
                .eq("status", general.lower())
                .order("created_at", desc=True)
                .limit(50)
                .execute()
            )
            order_rows = list(response.data or [])
        else:
            order_rows = find_orders_by_number(
                client.client, general
            ) or _search_by_phone_or_vendor(
                client, phone=general, vendor=general, full_phone=full_phone
            )
    else:
        if phone:
            # Admins who see four digits may search by exactly the last four.
            last_four = not full_phone and re.fullmatch(r"\d{4}", phone.strip())
            validated_phone = phone.strip() if last_four else _validate_phone(phone)
            order_rows = _search_by_phone(client, validated_phone, full_phone=full_phone)
        if vendor and not order_rows:
            validated_vendor = _sanitize_search(vendor, field="vendor")
            order_rows = _search_by_vendor(client, validated_vendor)
        if not full_phone and (phone or vendor) and not order_rows:
            return []  # a partial number must not fall back to listing orders by status
        if status:
            validated_status = _validate_status(status)
            query = _table(client, "orders").select("*").eq("status", validated_status)
            if order_rows:
                allowed_ids = {str(row["id"]) for row in order_rows}
                order_rows = [row for row in order_rows if row["status"] == validated_status]
                if not order_rows:
                    response = query.in_("id", sorted(allowed_ids)).limit(50).execute()
                    order_rows = list(response.data or [])
            else:
                if before is not None:
                    before_iso = before.isoformat()
                    if before_id is not None:
                        query = query.or_(
                            f"created_at.lt.{before_iso},"
                            f"and(created_at.eq.{before_iso},id.lt.{before_id})"
                        )
                    else:
                        query = query.lt("created_at", before_iso)
                response = (
                    query.order("created_at", desc=True)
                    .order("id", desc=True)
                    .limit(limit)
                    .execute()
                )
                order_rows = list(response.data or [])

    vendor_ids = {str(row["vendor_id"]) for row in order_rows}
    customer_ids = {str(row["customer_id"]) for row in order_rows}
    vendors = _load_vendor_map(client, vendor_ids)
    profiles = _load_profile_map(client, customer_ids)
    totals = load_order_totals(client.client, order_rows)
    return [
        _order_to_search_item(row, vendors=vendors, profiles=profiles, totals=totals)
        for row in order_rows
    ]


def _search_by_phone(
    client: ServiceRoleClient, phone: str, *, full_phone: bool = True
) -> list[dict[str, Any]]:
    pattern = phone_ilike_pattern(phone, full=full_phone)
    if pattern is None:
        return []  # a partial number never matches for admins who only see four digits
    profile_response = (
        _table(client, "profiles").select("id").ilike("phone", pattern).limit(50).execute()
    )
    profile_rows = profile_response.data or []
    if not profile_rows:
        return []
    customer_ids = [row["id"] for row in profile_rows]
    order_response = (
        _table(client, "orders")
        .select("*")
        .in_("customer_id", customer_ids)
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    return list(order_response.data or [])


def _search_by_vendor(client: ServiceRoleClient, vendor_query: str) -> list[dict[str, Any]]:
    vendor_response = (
        _table(client, "vendors")
        .select("id")
        .or_(f"slug.ilike.%{vendor_query}%,display_name.ilike.%{vendor_query}%")
        .limit(50)
        .execute()
    )
    vendor_rows = vendor_response.data or []
    if not vendor_rows:
        return []
    vendor_ids = [row["id"] for row in vendor_rows]
    order_response = (
        _table(client, "orders")
        .select("*")
        .in_("vendor_id", vendor_ids)
        .order("created_at", desc=True)
        .limit(50)
        .execute()
    )
    return list(order_response.data or [])


def _search_by_phone_or_vendor(
    client: ServiceRoleClient, *, phone: str, vendor: str, full_phone: bool = True
) -> list[dict[str, Any]]:
    by_phone = _search_by_phone(client, phone, full_phone=full_phone)
    by_vendor = _search_by_vendor(client, vendor)
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for row in by_phone + by_vendor:
        row_id = str(row["id"])
        if row_id not in seen:
            seen.add(row_id)
            merged.append(row)
    return merged[:50]


def _load_order_row(client: ServiceRoleClient, order_id: str) -> dict[str, Any]:
    response = _table(client, "orders").select("*").eq("id", order_id).maybe_single().execute()
    row = response.data
    if not row:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return cast(dict[str, Any], row)


def _load_checkout_contact_phone(
    client: ServiceRoleClient, order_row: dict[str, Any]
) -> str | None:
    """The phone typed at checkout for a cash order (None for other orders or when absent)."""
    if not order_row.get("cod") or order_row.get("cod_phone_confirmed_at"):
        return None  # not a cash order, or the call is already recorded
    return _load_typed_phone(client, order_row)


def _load_typed_phone(client: ServiceRoleClient, order_row: dict[str, Any]) -> str | None:
    """The number typed at checkout, whatever the payment method."""
    if not order_row.get("checkout_group_id"):
        return None
    response = (
        _table(client, "checkout_groups")
        .select("contact_phone")
        .eq("id", str(order_row["checkout_group_id"]))
        .maybe_single()
        .execute()
    )
    row = response.data
    phone = row.get("contact_phone") if isinstance(row, dict) else None
    return str(phone).strip() or None if phone else None


def _build_order_detail(
    client: ServiceRoleClient,
    order_row: dict[str, Any],
    *,
    include_checkout_phone: bool = False,
) -> OrderDetailOut:
    order_id = str(order_row["id"])
    vendor_map = _load_vendor_map(client, {str(order_row["vendor_id"])})
    profile_map = _load_profile_map(client, {str(order_row["customer_id"])})
    vendor = vendor_map.get(str(order_row["vendor_id"]), {})
    profile = profile_map.get(str(order_row["customer_id"]), {})

    items_response = _table(client, "order_items").select("*").eq("order_id", order_id).execute()
    item_rows = list(items_response.data or [])
    resolved_titles = resolve_missing_titles(client.client, item_rows)
    items = [
        OrderItemOut(
            id=row["id"],
            item_kind=row["item_kind"],
            qty=row["qty"],
            unit_price_ngwee=row["unit_price_ngwee"],
            title_snapshot=display_title(row, resolved_titles),
        )
        for row in item_rows
    ]

    payments_response = (
        _table(client, "payments")
        .select("id, rail, amount_ngwee, status, lenco_reference, created_at")
        .eq("checkout_group_id", order_row["checkout_group_id"])
        .order("created_at", desc=True)
        .execute()
    )
    payments = [
        PaymentOut(
            id=row["id"],
            rail=row["rail"],
            amount_ngwee=row["amount_ngwee"],
            status=row["status"],
            lenco_reference=row["lenco_reference"],
            created_at=_parse_timestamp(row["created_at"]),
        )
        for row in (payments_response.data or [])
    ]

    ledger_response = (
        _table(client, "ledger_transactions")
        .select("id, kind, created_at")
        .eq("order_id", order_id)
        .order("created_at", desc=True)
        .execute()
    )
    ledger_rows = ledger_response.data or []
    txn_ids = [row["id"] for row in ledger_rows]
    postings_by_txn: dict[str, list[LedgerPostingOut]] = {str(txn_id): [] for txn_id in txn_ids}
    if txn_ids:
        postings_response = (
            _table(client, "ledger_postings")
            .select("id, transaction_id, account_id, amount_ngwee")
            .in_("transaction_id", txn_ids)
            .execute()
        )
        for posting in postings_response.data or []:
            txn_key = str(posting["transaction_id"])
            postings_by_txn.setdefault(txn_key, []).append(
                LedgerPostingOut(
                    id=posting["id"],
                    account_id=posting["account_id"],
                    amount_ngwee=posting["amount_ngwee"],
                )
            )

    ledger = [
        LedgerTransactionOut(
            id=row["id"],
            kind=row["kind"],
            created_at=_parse_timestamp(row["created_at"]),
            postings=postings_by_txn.get(str(row["id"]), []),
        )
        for row in ledger_rows
    ]

    timeline_response = (
        _table(client, "order_events")
        .select("id, actor, from_status, to_status, note, created_at")
        .eq("order_id", order_id)
        .order("created_at", desc=True)
        .limit(100)
        .execute()
    )
    timeline = [
        TimelineEventOut(
            id=row["id"],
            actor=row.get("actor"),
            from_status=row.get("from_status"),
            to_status=row.get("to_status"),
            note=row.get("note"),
            created_at=_parse_timestamp(row["created_at"]),
        )
        for row in (timeline_response.data or [])
    ]

    # While a parcel is waiting for or with the rider, a buyer with no profile phone
    # is reached on the number typed at checkout (same fallback as the dispatch
    # board; masked below like any other). Outside that window it stays unshown.
    customer_phone = str(profile.get("phone") or "").strip() or None
    typed_phone = None
    if (
        customer_phone is None
        and order_row.get("fulfilment") == "delivery"
        and order_row.get("status") in {"ready", "shipped"}
    ):
        typed_phone = _load_typed_phone(client, order_row)

    confirmed_at = order_row.get("cod_phone_confirmed_at")
    confirmed_by = order_row.get("cod_phone_confirmed_by")

    return OrderDetailOut(
        id=order_row["id"],
        status=order_row["status"],
        fulfilment=order_row["fulfilment"],
        cod=bool(order_row.get("cod")),
        cod_phone_confirmed_at=(
            _parse_timestamp(confirmed_at) if confirmed_at is not None else None
        ),
        cod_phone_confirmed_by=confirmed_by if confirmed_by is not None else None,
        delivery_fee_ngwee=int(order_row.get("delivery_fee_ngwee") or 0),
        checkout_group_id=order_row["checkout_group_id"],
        vendor_id=order_row["vendor_id"],
        vendor_display_name=vendor.get("display_name") or "—",
        vendor_slug=vendor.get("slug") or "—",
        customer_id=order_row["customer_id"],
        customer_phone=customer_phone or typed_phone,
        customer_phone_unverified=typed_phone is not None,
        checkout_contact_phone=(
            _load_checkout_contact_phone(client, order_row) if include_checkout_phone else None
        ),
        customer_display_name=profile.get("display_name"),
        created_at=_parse_timestamp(order_row["created_at"]),
        items=items,
        payments=payments,
        service_obligations=(
            list_service_obligations(client.client, order_id=order_id)
            if any(item.item_kind == "service_deposit" for item in items)
            else []
        ),
        ledger=ledger,
        timeline=timeline,
        cod_booking=_cod_booking_out(order_row, ledger),
    )


def _cod_booking_out(order_row: dict[str, Any], ledger: list[Any]) -> CodBookingOut | None:
    """The cash booking's state, for delivered cash orders and those already booked."""
    if not order_row.get("cod"):
        return None
    from app.services.payments.cod import cash_booking_preview, cod_booking_status

    if not any(txn.kind in _CASH_BOOKED_KINDS for txn in ledger):
        if order_row.get("status") not in ("delivered", "completed"):
            return None
        preview = cash_booking_preview(str(order_row["id"]))
        if preview is None:
            return None
        return CodBookingOut(state="none", collected_by=preview[0], blocked_reason=preview[1])

    status = cod_booking_status(str(order_row["id"]))
    if status is None or status.state == "none":
        return None
    return CodBookingOut(state=status.state, missing=list(status.missing))


_CASH_BOOKED_KINDS = frozenset(
    {"cod_collected", "cod_collected_by_vendor", "door_payment_collected"}
)


def _courier_label(courier: Courier, courier_other: str | None) -> str:
    if courier == "yango":
        return "Yango"
    if courier == "indrive":
        return "inDrive"
    return (courier_other or "Other").strip()


def _build_dispatch_note(body: DispatchRequest) -> str:
    label = _courier_label(body.courier, body.courier_other)
    return f"[dispatch] courier={label} | tracking: {body.tracking_note.strip()}"


def enforce_dual_note(*, reason: str, confirmation_phrase: str) -> None:
    """Reject manual escrow ops unless both notes are present and valid."""
    if not reason.strip():
        raise AppError(
            code="validation_error",
            message="reason is required for manual escrow operations",
            http_status=422,
            details={"field": "reason"},
        )
    if not confirmation_phrase.strip():
        raise AppError(
            code="validation_error",
            message="confirmation_phrase is required for manual escrow operations",
            http_status=422,
            details={"field": "confirmation_phrase"},
        )
    if confirmation_phrase.strip() != MANUAL_ESCROW_CONFIRMATION_PHRASE:
        raise AppError(
            code="validation_error",
            message="confirmation_phrase does not match the required phrase",
            http_status=422,
            details={"expected": MANUAL_ESCROW_CONFIRMATION_PHRASE},
        )


def _manual_escrow_template(operation: EscrowOperation) -> str:
    return "manual_escrow_hold" if operation == "hold" else "manual_escrow_release"


def _ledger_template_for_operation(operation: EscrowOperation) -> tuple[Any, dict[str, int]]:
    from app.services.ledger.templates import LedgerTemplate

    if operation == "hold":
        return LedgerTemplate.ESCROW_HOLD, {}
    return LedgerTemplate.REFUND_LANE1, {}


def _ledger_amount_arg(operation: EscrowOperation, amount_ngwee: int) -> dict[str, int]:
    if operation == "hold":
        return {"order_amount_ngwee": amount_ngwee}
    return {"refund_ngwee": amount_ngwee}


def _load_ledger_post_transaction() -> Any | None:
    try:
        module = importlib.import_module("app.services.ledger.engine")
    except ImportError:
        return None
    post_transaction = getattr(module, "post_transaction", None)
    return post_transaction if callable(post_transaction) else None


def _build_manual_escrow_postings(
    operation: EscrowOperation, amount_ngwee: int
) -> list[ManualLedgerPosting]:
    if operation == "hold":
        return [
            ManualLedgerPosting(account_kind="platform_cash", amount_ngwee=amount_ngwee),
            ManualLedgerPosting(account_kind="escrow", amount_ngwee=-amount_ngwee),
        ]
    return [
        ManualLedgerPosting(account_kind="escrow", amount_ngwee=amount_ngwee),
        ManualLedgerPosting(account_kind="platform_cash", amount_ngwee=-amount_ngwee),
    ]


def post_manual_escrow_transaction(
    *,
    order_id: str,
    operation: EscrowOperation,
    amount_ngwee: int,
    reason: str,
    confirmation_phrase: str,
    actor_id: str,
    service_client: ServiceRoleClient,
) -> ManualLedgerResult:
    """Post a balanced manual escrow hold/release via the ledger engine (or local stub)."""
    enforce_dual_note(reason=reason, confirmation_phrase=confirmation_phrase)
    template = _manual_escrow_template(operation)
    idempotency_key = f"manual-{operation}-{order_id}-{amount_ngwee}-{reason.strip()[:40]}"

    post_transaction = _load_ledger_post_transaction()
    if post_transaction is not None:
        ledger_template, _ = _ledger_template_for_operation(operation)
        guard: dict[str, str] = {}
        if operation == "release":
            from app.services.escrow.release_accounting import (  # noqa: PLC0415
                manual_release_guard_sql,
            )

            guard["precondition_sql"] = manual_release_guard_sql(order_id, amount_ngwee)
        try:
            posted = post_transaction(
                idempotency_key=idempotency_key,
                template=ledger_template,
                order_id=order_id,
                **guard,
                **_ledger_amount_arg(operation, amount_ngwee),
            )
        except Exception as exc:
            if "escrow_release_exceeds_held" in str(exc):
                raise _release_exceeds_held(None, amount_ngwee) from exc
            raise
        postings = _build_manual_escrow_postings(operation, amount_ngwee)
        return ManualLedgerResult(
            transaction_id=str(posted.id),
            template=f"{template}|manual",
            manual=True,
            postings=postings,
        )

    # The ledger engine ships in the same package as this router, so at request
    # time the lazy import always resolves; a None here means a genuine
    # misconfiguration. Fail loudly rather than post a manual escrow through a
    # non-audited path (M08-P05).
    raise AppError(
        code="ledger_engine_unavailable",
        message="Ledger engine is unavailable; manual escrow cannot be posted",
        http_status=500,
    )


@orders_router.get("/search", response_model=list[OrderSearchItem])
async def search_orders(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    order_id: Annotated[str | None, Query(max_length=MAX_SEARCH_LEN)] = None,
    phone: Annotated[str | None, Query(max_length=MAX_SEARCH_LEN)] = None,
    vendor: Annotated[str | None, Query(max_length=MAX_SEARCH_LEN)] = None,
    status: Annotated[str | None, Query(max_length=32)] = None,
    q: Annotated[str | None, Query(max_length=MAX_SEARCH_LEN)] = None,
    before: Annotated[datetime | None, Query()] = None,
    before_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=RECENT_PAGE)] = RECENT_PAGE,
) -> list[OrderSearchItem]:
    """With no criteria, returns the newest orders; page with ``before`` / ``before_id``.

    Searching by a full phone number works for everyone who can search; the answer shows the
    full number only to admins who may contact the customer, others see the last four digits.
    """
    full_phone = can_view_full_phone(current_user, service_client)
    items = _search_orders(
        service_client,
        order_id=order_id,
        phone=phone,
        vendor=vendor,
        status=status,
        q=q,
        before=before,
        before_id=str(before_id) if before_id is not None else None,
        limit=limit,
        full_phone=full_phone,
    )
    if full_phone:
        return items
    return [
        item.model_copy(update={"customer_phone": mask_phone_last4(item.customer_phone)})
        for item in items
    ]


@orders_router.get("/{order_id}", response_model=OrderDetailOut)
async def get_order_detail(
    order_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderDetailOut:
    row = _load_order_row(service_client, str(order_id))
    may_confirm = can_view_full_phone(current_user, service_client)
    detail = _build_order_detail(service_client, row, include_checkout_phone=may_confirm)
    if may_confirm:
        return detail
    return detail.model_copy(update={"customer_phone": mask_phone_last4(detail.customer_phone)})


@orders_router.post("/{order_id}/dispatch", response_model=DispatchResponse)
async def manual_dispatch(
    order_id: UUID,
    body: DispatchRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> DispatchResponse:
    order_key = str(order_id)
    before_row = _load_order_row(service_client, order_key)
    from app.services.orders.cod_phone_confirm import require_cod_phone_confirmed_for_dispatch

    require_cod_phone_confirmed_for_dispatch(before_row)
    before = {"status": before_row["status"]}
    note = _build_dispatch_note(body)

    outcome = transition_order(
        order_id=order_key,
        event=body.event,
        actor_role=ActorRole.ADMIN,
        actor_id=current_user.id,
        note=note,
    )

    from app.services.orders.state import fetch_latest_audit_event  # noqa: PLC0415

    latest = fetch_latest_audit_event(order_key)
    recorder.record(
        action="admin.orders.dispatch",
        entity_type="order",
        entity_id=order_key,
        before=before,
        after={
            "status": outcome.to_status.value,
            "event": outcome.event.value,
            "courier": body.courier,
            "tracking_note": body.tracking_note,
        },
    )
    return DispatchResponse(
        order_id=order_id,
        from_status=outcome.from_status.value,
        to_status=outcome.to_status.value,
        event=outcome.event.value,
        timeline_event_id=latest["id"] if latest else None,
    )


def _assert_goods_returned_allowed(
    service_client: ServiceRoleClient,
    current_user: CurrentUser,
    *,
    order_id: str,
    status: str,
) -> None:
    """Restocking a shipped order is a full-admin act (it relaxes the order authority check)
    and only when no courier job still holds the goods."""
    if not current_user.roles.intersection({"admin", "superadmin"}):
        raise AppError(
            code="forbidden", message="Only a full admin can mark goods returned", http_status=403
        )
    if status != "shipped":
        raise AppError(
            code="validation_error",
            message="Goods can only be marked as returned on a shipped order",
            http_status=400,
            details={"order_status": status},
        )
    live = (
        _table(service_client, "dispatch_requests")
        .select("id")
        .eq("order_id", order_id)
        .in_("status", sorted(s.value for s in ACTIVE_STATUSES))
        .limit(1)
        .execute()
    )
    if list(live.data or []):
        raise AppError(
            code="conflict",
            message="A courier job is still open for this order. Close it first",
            http_status=409,
        )


@orders_router.post("/{order_id}/intervene", response_model=InterventionResponse)
async def intervene_order(
    order_id: UUID,
    body: InterventionRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> InterventionResponse:
    order_key = str(order_id)
    before_row = _load_order_row(service_client, order_key)
    before = {"status": before_row["status"]}
    if body.goods_returned:
        _assert_goods_returned_allowed(
            service_client, current_user, order_id=order_key, status=str(before_row["status"])
        )

    try:
        outcome = transition_order(
            order_id=order_key,
            event=body.event,
            actor_role=ActorRole.ADMIN,
            actor_id=current_user.id,
            note=body.reason.strip(),
            refund_path=body.refund_path,
            return_restock=body.goods_returned,
            require_no_courier_job=body.goods_returned,
        )
    except OrderTransitionError as exc:
        raise exc

    recorder.record(
        action="admin.orders.intervene",
        entity_type="order",
        entity_id=order_key,
        before=before,
        after={
            "status": outcome.to_status.value,
            "event": outcome.event.value,
            "goods_returned": body.goods_returned,
        },
        reason=body.reason,
    )
    return InterventionResponse(
        order_id=order_id,
        from_status=outcome.from_status.value,
        to_status=outcome.to_status.value,
        event=outcome.event.value,
    )


MANUAL_ESCROW_FLAG = "admin_manual_escrow"


def _require_release_within_held(
    order_id: str, operation: EscrowOperation, amount_ngwee: int
) -> None:
    """Fast, friendly refusal. The authoritative check runs inside the posting transaction.

    Fails closed: a strict read, so an unreadable ledger is a 503, never a silent zero.
    """
    if operation != "release":
        return
    from app.services.escrow.release_accounting import (  # noqa: PLC0415
        ReleaseAccountingError,
        release_remainder_snapshot,
    )

    try:
        held, _, _ = release_remainder_snapshot(order_id)
    except ReleaseAccountingError as exc:
        raise AppError(
            code="escrow_balance_lookup_failed",
            message="Could not read the held escrow balance; nothing was posted",
            http_status=503,
        ) from exc
    if amount_ngwee > held:
        raise _release_exceeds_held(held, amount_ngwee)


def _release_exceeds_held(held: int | None, amount_ngwee: int) -> AppError:
    details: dict[str, int] = {"requested_ngwee": amount_ngwee}
    if held is not None:
        details["held_ngwee"] = max(held, 0)
    return AppError(
        code="escrow_release_exceeds_held",
        message="Release is larger than the escrow still held for this order",
        http_status=409,
        details=details,
    )


@orders_router.post("/{order_id}/escrow", response_model=EscrowResponse)
async def manual_escrow(
    order_id: UUID,
    body: EscrowRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> EscrowResponse:
    order_key = str(order_id)
    _load_order_row(service_client, order_key)
    # Off for the pilot: a hand-posted escrow hold/release moves ledger money with no
    # state-machine guard. Fail closed (missing flag row = 404 feature_disabled).
    require_flag(service_client, MANUAL_ESCROW_FLAG)
    _require_release_within_held(order_key, body.operation, body.amount_ngwee)

    ledger_result = post_manual_escrow_transaction(
        order_id=order_key,
        operation=body.operation,
        amount_ngwee=body.amount_ngwee,
        reason=body.reason,
        confirmation_phrase=body.confirmation_phrase,
        actor_id=current_user.id,
        service_client=service_client,
    )
    if ledger_result.balance_sum_ngwee != 0:
        raise AppError(
            code="ledger_imbalance",
            message="Manual escrow postings must balance to zero",
            http_status=500,
            details={"balance_sum_ngwee": ledger_result.balance_sum_ngwee},
        )

    recorder.record(
        action="admin.orders.escrow",
        entity_type="order",
        entity_id=order_key,
        before=None,
        after={
            "operation": body.operation,
            "amount_ngwee": body.amount_ngwee,
            "transaction_id": ledger_result.transaction_id,
            "manual": ledger_result.manual,
        },
        reason=body.reason,
    )
    return EscrowResponse(
        order_id=order_id,
        operation=body.operation,
        transaction_id=ledger_result.transaction_id,
        amount_ngwee=body.amount_ngwee,
        manual=ledger_result.manual,
        balance_sum_ngwee=ledger_result.balance_sum_ngwee,
    )


admin_router.include_router(orders_router)
