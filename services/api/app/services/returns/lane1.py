"""Lane-1 returns (faulty/wrong) — window/evidence gates, accept→refund, contest→dispute."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

from app.errors import AppError
from app.services.branches.context import scope_owner_vendor_query
from app.services.identity import AuthLookupError
from app.services.ledger.engine import (
    LedgerAccountNotFoundError,
    LedgerError,
    ensure_vendor_ledger_accounts,
    post_transaction,
    resolve_account_id,
    resolve_posting_account_ids,
)
from app.services.ledger.templates import TEMPLATE_REGISTRY, AccountRef, LedgerTemplate
from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES
from app.services.refunds.execute import (
    _cod_cash_collected,
    _order_is_cod,
    ensure_refund_allowed,
    execute_refund,
)
from app.services.refunds.math import compute_lane1_refund
from app.services.refunds.payout_port import CustomerRail
from app.services.returns import hand_refund_policy as policy
from app.services.returns.park import park_return_for_hand_refund

logger = logging.getLogger(__name__)

REPORT_WINDOW_HOURS = 48
DEFAULT_RETURN_SHIPPING_NGWEE = 5_000
RETURN_VENDOR_NOTIFY_TEMPLATE = "return-vendor-action-required"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _parse_timestamp(value: str) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _load_delivered_at(service_client: ServiceRoleClient, order_id: str) -> datetime | None:
    response = (
        service_client.client.table("order_events")
        .select("created_at, to_status")
        .eq("order_id", order_id)
        .eq("to_status", "delivered")
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    if not rows:
        return None
    created_at = str(rows[0].get("created_at") or "")
    return _parse_timestamp(created_at)


def _within_report_window(delivered_at: datetime | None, *, now: datetime | None = None) -> bool:
    if delivered_at is None:
        return False
    reference = now or datetime.now(tz=UTC)
    return reference - delivered_at <= timedelta(hours=REPORT_WINDOW_HOURS)


def _load_order_item_context(
    service_client: ServiceRoleClient,
    order_item_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("order_items")
        .select("id, order_id, qty, unit_price_ngwee, title_snapshot")
        .eq("id", order_item_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Order item not found", http_status=404)
    return row


def _delivery_already_refunded(
    service_client: ServiceRoleClient, *, order_id: str, own_source_key: str
) -> bool:
    """True when another active refund on this order already returned the delivery fee.

    Lane 1 refunds the full delivery fee with the first returned item; later item
    returns must not refund it again (the cumulative refund cap would reject them).
    """
    rows = (
        service_client.client.table("refunds")
        .select("source_key, status, breakdown")
        .eq("order_id", order_id)
        .execute()
    ).data or []
    for r in rows:
        if str(r.get("status")) not in ACTIVE_REFUND_STATUSES:
            continue
        if r.get("source_key") == own_source_key:
            continue
        breakdown = r.get("breakdown")
        delivery = breakdown.get("delivery_fee_ngwee") if isinstance(breakdown, dict) else None
        # Only a refund that actually returned delivery counts (an item-only or
        # late-collection refund does not).
        if isinstance(delivery, int) and not isinstance(delivery, bool) and delivery > 0:
            return True
    return False


def _load_order_row(service_client: ServiceRoleClient, order_id: str) -> dict[str, Any]:
    response = (
        service_client.client.table("orders")
        .select(
            "id, customer_id, vendor_id, delivery_fee_ngwee, status, cod, "
            "delivery_funding, delivery_funded_ngwee, fulfilment"
        )
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return row


def _assert_customer_owns_item(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
    customer_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    item = _load_order_item_context(service_client, order_item_id)
    order = _load_order_row(service_client, str(item["order_id"]))
    if str(order.get("customer_id")) != customer_id:
        raise AppError(code="not_found", message="Order item not found", http_status=404)
    return item, order


def _assert_evidence_paths(
    evidence_paths: list[str],
    *,
    customer_id: str,
    order_id: str,
) -> None:
    if len(evidence_paths) < 1:
        raise AppError(
            code="validation_error",
            message="At least one photo evidence file is required",
            http_status=400,
            details={"evidence_paths": "required"},
        )
    expected_prefix = f"orders/{customer_id}/{order_id}/"
    for path in evidence_paths:
        normalized = path.replace("\\", "/").lstrip("/")
        if not normalized.startswith(expected_prefix) or ".." in normalized:
            raise AppError(
                code="validation_error",
                message="Evidence path must belong to this order",
                http_status=422,
                details={"path": path},
            )


def _item_ngwee(item: dict[str, Any]) -> int:
    qty = item.get("qty", 0)
    unit = item.get("unit_price_ngwee", 0)
    if not isinstance(qty, int) or not isinstance(unit, int):
        return 0
    return qty * unit


def _lane1_fee_breakdown(*, item: dict[str, Any], order: dict[str, Any]) -> dict[str, int | str]:
    item_total = _item_ngwee(item)
    delivery = int(order.get("delivery_fee_ngwee", 0))
    amounts = compute_lane1_refund(item_ngwee=item_total, delivery_fee_ngwee=delivery)
    return {
        "item_ngwee": amounts.item_ngwee,
        "delivery_ngwee": amounts.delivery_fee_ngwee,
        "total_ngwee": amounts.refund_ngwee,
        "return_shipping_charged_to": "vendor",
    }


def assert_order_item_owned(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
    customer_id: str,
) -> None:
    """404 (identical for missing and foreign items) unless the customer owns the item."""
    _assert_customer_owns_item(
        service_client,
        order_item_id=order_item_id,
        customer_id=customer_id,
    )


def preview_lane1_breakdown(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
    customer_id: str,
) -> dict[str, Any]:
    """Return lane-1 refund breakdown for customer preview (no side effects)."""
    item, order = _assert_customer_owns_item(
        service_client,
        order_item_id=order_item_id,
        customer_id=customer_id,
    )
    delivered_at = _load_delivered_at(service_client, str(order["id"]))
    return {
        "lane": 1,
        "order_item_id": order_item_id,
        "order_id": str(order["id"]),
        "within_window": _within_report_window(delivered_at),
        "fee_breakdown": _lane1_fee_breakdown(item=item, order=order),
    }


def _load_return_shipping_ngwee(service_client: ServiceRoleClient, *, order: dict[str, Any]) -> int:
    delivery_fallback = int(order.get("delivery_fee_ngwee", 0)) or DEFAULT_RETURN_SHIPPING_NGWEE
    try:
        response = (
            service_client.client.table("platform_config")
            .select("value")
            .eq("key", "lane1_return_shipping_ngwee")
            .maybe_single()
            .execute()
        )
        row = _single_row(response)
        if row is None:
            return delivery_fallback
        value = row.get("value")
        if isinstance(value, int):
            return max(value, 0)
        if isinstance(value, str) and value.isdigit():
            return int(value)
    except Exception:
        logger.warning(
            "Could not read lane1_return_shipping_ngwee; using delivery fallback",
            exc_info=True,
        )
    return delivery_fallback


def _notify_vendor(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    order_id: str,
    vendor_id: str,
) -> None:
    enqueue_outbox_row(
        service_client.client,
        event_type="return-vendor-action",
        entity_id=return_id,
        channel="whatsapp",
        template=RETURN_VENDOR_NOTIFY_TEMPLATE,
        payload={
            "return_id": return_id,
            "order_id": order_id,
            "vendor_id": vendor_id,
        },
    )


def create_lane1_return(
    service_client: ServiceRoleClient,
    *,
    order_item_id: str,
    customer_id: str,
    evidence_paths: list[str],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Create a lane-1 return request after window/evidence gates."""
    item, order = _assert_customer_owns_item(
        service_client,
        order_item_id=order_item_id,
        customer_id=customer_id,
    )
    order_id = str(order["id"])
    status = str(order.get("status", ""))
    if status not in {"shipped", "delivered", "completed"}:
        raise AppError(
            code="validation_error",
            message="Returns can only be filed after the order has shipped",
            http_status=409,
            details={"status": status},
        )

    _assert_evidence_paths(evidence_paths, customer_id=customer_id, order_id=order_id)

    delivered_at = _load_delivered_at(service_client, order_id)
    if not _within_report_window(delivered_at, now=now):
        raise AppError(
            code="validation_error",
            message="The 48-hour return window has expired",
            http_status=400,
            details={"window_hours": REPORT_WINDOW_HOURS},
        )

    existing = (
        service_client.client.table("returns")
        .select("id, status")
        .eq("order_item_id", order_item_id)
        .in_("status", ["requested", "approved", "awaiting_hand_refund", "completed"])
        .limit(1)
        .execute()
    )
    if _rows(existing):
        raise AppError(
            code="validation_error",
            message="A return is already in progress for this item",
            http_status=409,
        )

    fee_breakdown = _lane1_fee_breakdown(item=item, order=order)
    return_id = str(uuid4())
    row = {
        "id": return_id,
        "order_item_id": order_item_id,
        "lane": 1,
        "evidence_paths": evidence_paths,
        "fee_breakdown": fee_breakdown,
        "status": "requested",
    }
    try:
        response = service_client.client.table("returns").insert(row).execute()
    except Exception as exc:  # noqa: BLE001 - postgrest error type varies by client version
        if _is_unique_violation(exc):
            # Two simultaneous requests for one item: the unique index lets one in.
            raise AppError(
                code="validation_error",
                message="A return is already in progress for this item",
                http_status=409,
            ) from exc
        raise
    inserted = _single_row(response)
    if inserted is None:
        rows = _rows(response)
        inserted = rows[0] if rows else row

    _notify_vendor(
        service_client,
        return_id=str(inserted.get("id", return_id)),
        order_id=order_id,
        vendor_id=str(order["vendor_id"]),
    )
    return inserted


def _load_return_row(service_client: ServiceRoleClient, return_id: str) -> dict[str, Any]:
    response = (
        service_client.client.table("returns")
        .select("*")
        .eq("id", return_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Return not found", http_status=404)
    return row


def _cas_update_return_status(
    service_client: ServiceRoleClient,
    return_id: str,
    *,
    expected_status: str,
    new_status: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = (
        service_client.client.table("returns")
        .update({"status": new_status, **(extra or {})})
        .eq("id", return_id)
        .eq("status", expected_status)
        .execute()
    )
    row = _single_row(response)
    if row is None:
        rows = _rows(response)
        if not rows:
            raise AppError(
                code="return_transition_conflict",
                message="Concurrent transition changed return state",
                http_status=409,
            )
        row = rows[0]
    return row


def _load_vendor_for_owner(service_client: ServiceRoleClient, owner_user_id: str) -> dict[str, Any]:
    response = (
        scope_owner_vendor_query(
            service_client.client.table("vendors")
            .select("id, owner_user_id")
            .eq("owner_user_id", owner_user_id)
        )
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="forbidden", message="Vendor profile not found", http_status=403)
    return row


def _assert_vendor_owns_return(
    service_client: ServiceRoleClient,
    *,
    return_row: dict[str, Any],
    vendor_owner_id: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    vendor = _load_vendor_for_owner(service_client, vendor_owner_id)
    item = _load_order_item_context(service_client, str(return_row["order_item_id"]))
    order = _load_order_row(service_client, str(item["order_id"]))
    if str(order.get("vendor_id")) != str(vendor["id"]):
        raise AppError(code="not_found", message="Return not found", http_status=404)
    return vendor, item, order


def load_verified_refund_destination(
    service_client: ServiceRoleClient, *, order_id: str, customer_id: str
) -> tuple[str, CustomerRail]:
    """Where an automatic return refund may go: a number the customer proved they hold.

    ``profiles.phone`` is customer-editable, so it is not trusted on its own. This uses
    the same rule as event refunds: the Mobile Money number that paid, else the
    SMS-confirmed phone that matches the profile. Otherwise the accept is refused
    (before anything changes) so support can confirm a number.
    """
    from app.services.events.refund_jobs import load_customer_refund_destination

    try:
        destination = load_customer_refund_destination(
            cast(Any, service_client), order_id=order_id, customer_id=customer_id
        )
    except AuthLookupError as exc:
        raise AppError(
            code="refund.destination_check_unavailable",
            message="Could not check the customer's refund number right now. Try again shortly.",
            http_status=503,
        ) from exc
    if destination is None:
        raise AppError(
            code="refund.destination_unverified",
            message=(
                "No verified Mobile Money number for this customer. "
                "Support must confirm one before the refund can be sent."
            ),
            http_status=422,
        )
    return destination


# Platform accounts the lane-1 refund legs (escrow, platform_cash, marketing_expense) and the
# post-release clawback (delivery_revenue) post to; seeded by migrations, checked up front.
_LANE1_PLATFORM_ACCOUNT_KINDS = (
    "escrow",
    "platform_cash",
    "delivery_revenue",
    "marketing_expense",
)


def _return_shipping_clawback_kwargs(
    *, vendor_id: str, return_shipping_ngwee: int
) -> dict[str, Any]:
    """Single source for the shipping clawback args, shared by preflight and the real post."""
    return {"clawback_ngwee": return_shipping_ngwee, "vendor_id": vendor_id}


def _prepare_lane1_accept_ledger(*, vendor_id: str, return_shipping_ngwee: int) -> None:
    """Provision vendor ledger rows and validate return-shipping clawback before money writes."""
    try:
        ensure_vendor_ledger_accounts(vendor_id)
    except LedgerError as exc:
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not prepare vendor ledger accounts for this return",
            http_status=503,
        ) from exc

    try:
        for kind in _LANE1_PLATFORM_ACCOUNT_KINDS:
            resolve_account_id(AccountRef(kind))
        if return_shipping_ngwee <= 0:
            return
        clawback_template = TEMPLATE_REGISTRY[LedgerTemplate.CLAWBACK](
            **_return_shipping_clawback_kwargs(
                vendor_id=vendor_id, return_shipping_ngwee=return_shipping_ngwee
            )
        )
        resolve_posting_account_ids(clawback_template.legs)
    except LedgerAccountNotFoundError as exc:
        raise AppError(
            code="ledger_account_unavailable",
            message="Vendor ledger is not ready for return shipping recovery",
            http_status=503,
        ) from exc
    except (LedgerError, ValueError) as exc:
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not validate return shipping ledger accounts",
            http_status=503,
        ) from exc


def _charge_return_shipping_to_vendor(
    *,
    return_id: str,
    order_id: str,
    vendor_id: str,
    return_shipping_ngwee: int,
) -> str | None:
    if return_shipping_ngwee <= 0:
        return None
    posted = post_transaction(
        idempotency_key=f"return-{return_id}-shipping",
        template=LedgerTemplate.CLAWBACK,
        order_id=order_id,
        **_return_shipping_clawback_kwargs(
            vendor_id=vendor_id, return_shipping_ngwee=return_shipping_ngwee
        ),
    )
    return posted.id


# An `approved` return younger than this may still have its original accept in flight;
# only older ones are resumed, so two overlapping accepts never run the money steps together.
RESUME_APPROVED_AFTER = timedelta(minutes=2)


def _assert_approved_return_resumable(return_row: dict[str, Any]) -> str:
    """Return the ``updated_at`` stamp to claim on, or refuse (fail closed).

    A missing/unparseable stamp, or one younger than ``RESUME_APPROVED_AFTER``, means we
    cannot prove the original accept is dead, so the resume is refused.
    """
    raw = return_row.get("updated_at")
    stamp: datetime | None = None
    if raw is not None:
        try:
            stamp = raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw))
        except ValueError:
            stamp = None
    if (
        stamp is None
        or datetime.now(tz=UTC) - (stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC))
        < RESUME_APPROVED_AFTER
    ):
        raise AppError(
            code="return_accept_in_progress",
            message="This return is still being processed. Try again in a few minutes.",
            http_status=409,
        )
    return str(raw)


def _claim_approved_return_for_resume(
    service_client: ServiceRoleClient, return_id: str, *, seen_updated_at: str
) -> None:
    """Atomically take the resume: only one concurrent resumer can win.

    The update matches on the exact ``updated_at`` we read; the row trigger bumps it on
    success, so every other resumer (and the grace window) sees a fresh stamp and loses.
    """
    response = (
        service_client.client.table("returns")
        .update({"status": "approved"})
        .eq("id", return_id)
        .eq("status", "approved")
        .eq("updated_at", seen_updated_at)
        .execute()
    )
    if not _rows(response):
        raise AppError(
            code="return_transition_conflict",
            message="Concurrent transition changed return state",
            http_status=409,
        )


HAND_REFUND_PENDING_STATUS = "awaiting_hand_refund"


def _is_unique_violation(exc: Exception) -> bool:
    return "returns_delivery_once_per_order_uidx" in str(exc)


def shop_funded_delivery_ngwee(order: dict[str, Any]) -> int:
    """Delivery charge the shop carried for a free-delivery order (0 when it paid none)."""
    if order.get("delivery_funding") != "vendor" or order.get("fulfilment") != "delivery":
        return 0
    funded = order.get("delivery_funded_ngwee")
    return funded if isinstance(funded, int) and funded > 0 else 0


def _accept_cod_return_for_hand_refund(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    item: dict[str, Any],
    order: dict[str, Any],
) -> dict[str, Any]:
    """Vendor accepted a return on a cash order: wait for the hand refund.

    Writes only the status. No refund row, no ledger leg, no payout and no Lenco call:
    an admin records the refund the business sent by hand (``hand_refund.py``).
    """
    # The delivery fee is refunded once per order. Whether this return gets it is decided
    # inside one database transaction under the order lock (``park.py``), the same lock the
    # admin cancel and the record take, so it cannot race a re-assignment. If another return
    # holds it, or an earlier refund already gave it back, this one parks item only.
    breakdown = _load_return_row(service_client, return_id).get("fee_breakdown")
    paid_delivery = isinstance(breakdown, dict) and int(breakdown.get("delivery_ngwee") or 0) > 0
    wants_delivery = paid_delivery or (
        shop_funded_delivery_ngwee(order) > 0 and policy.SHOP_FAULT_REVERSES_SHOP_FUNDED_DELIVERY
    )
    park_return_for_hand_refund(
        return_id=return_id,
        order_id=str(order["id"]),
        wants_delivery=wants_delivery,
        item_ngwee=_item_ngwee(item),
    )
    updated = _load_return_row(service_client, return_id)
    updated["_order_item_title"] = item.get("title_snapshot")
    updated["_hand_refund"] = True
    return updated


def vendor_accept_lane1_return(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    vendor_owner_id: str,
) -> dict[str, Any]:
    """Vendor accepts lane-1 return → approve, full refund, return-shipping charge.

    Re-drivable: a return left in ``approved`` by a failure after the first CAS (refund,
    payout or shipping-clawback step) is resumed by accepting again. Every money step is
    idempotent on its own key (``return-{id}-refund`` / ``return-{id}-shipping``), so a
    resume never refunds or charges twice; only ``approved`` -> ``completed`` is left to do.
    """
    return_row = _load_return_row(service_client, return_id)
    if int(return_row.get("lane", 0)) != 1:
        raise AppError(code="validation_error", message="Not a lane-1 return", http_status=409)
    resuming = str(return_row.get("status")) == "approved"
    resume_stamp = _assert_approved_return_resumable(return_row) if resuming else None
    if str(return_row.get("status")) not in {"requested", "approved"}:
        raise AppError(
            code="validation_error",
            message="Return is not awaiting vendor response",
            http_status=409,
            details={"status": return_row.get("status")},
        )

    _vendor, item, order = _assert_vendor_owns_return(
        service_client,
        return_row=return_row,
        vendor_owner_id=vendor_owner_id,
    )
    order_id = str(order["id"])
    customer_id = str(order["customer_id"])
    vendor_id = str(order["vendor_id"])

    # Cash (pay at the door) orders have no Mobile Money number that paid, so no
    # automatic payout can run. Park the return for a refund sent by hand; the
    # Mobile Money / card guards below are untouched for every other order.
    if _order_is_cod(order):
        if resuming:
            # An `approved` cash return was started down the automatic path before cash
            # returns were hand-refunded. Never resume it into Lenco: an admin settles it.
            raise AppError(
                code="cod_return_manual_review",
                message="This cash order return needs a manual review by Convergeo",
                http_status=409,
                details={"order_id": order_id},
            )
        # Same rule as execute_refund: never refund a cash order whose cash the
        # platform has not booked as collected.
        if not _cod_cash_collected(order_id):
            raise AppError(
                code="cod_not_collected",
                message="The cash for this order has not been confirmed as collected yet",
                http_status=409,
                details={"order_id": order_id},
            )
        return _accept_cod_return_for_hand_refund(
            service_client, return_id=return_id, item=item, order=order
        )

    # Payout kill switch: accepting a lane-1 return creates a customer refund
    # payout. Refuse before the CAS so the return stays `requested` (re-drivable).
    ensure_refund_allowed(
        cast(Any, service_client),
        order_id=order_id,
        idempotency_key=f"return-{return_id}-refund",
        surface="returns_lane1_accept",
    )

    # Resolve the verified destination first: a refusal leaves the return `requested`.
    customer_momo, customer_rail = load_verified_refund_destination(
        service_client, order_id=order_id, customer_id=customer_id
    )

    return_shipping_ngwee = _load_return_shipping_ngwee(service_client, order=order)
    _prepare_lane1_accept_ledger(
        vendor_id=vendor_id,
        return_shipping_ngwee=return_shipping_ngwee,
    )

    if resume_stamp is not None:
        _claim_approved_return_for_resume(service_client, return_id, seen_updated_at=resume_stamp)
    else:
        _cas_update_return_status(
            service_client,
            return_id,
            expected_status="requested",
            new_status="approved",
        )

    refund_result = execute_refund(
        service_client=cast(Any, service_client),
        order_id=order_id,
        lane=1,
        customer_rail=customer_rail,
        customer_momo=customer_momo,
        idempotency_key=f"return-{return_id}-refund",
        # Scope the refund to the returned item (+ full delivery, per the lane-1
        # preview) rather than the whole order, so a single-item return on a
        # multi-item order no longer refunds the items the customer keeps.
        item_ngwee_override=_item_ngwee(item),
        # Delivery is refunded once per order: zero it when an earlier refund took it.
        delivery_fee_ngwee_override=(
            0
            if _delivery_already_refunded(
                service_client, order_id=order_id, own_source_key=f"return-{return_id}-refund"
            )
            else None
        ),
    )

    shipping_txn_id = _charge_return_shipping_to_vendor(
        return_id=return_id,
        order_id=order_id,
        vendor_id=vendor_id,
        return_shipping_ngwee=return_shipping_ngwee,
    )

    _cas_update_return_status(
        service_client,
        return_id,
        expected_status="approved",
        new_status="completed",
    )

    updated = _load_return_row(service_client, return_id)
    updated["_refund"] = {
        "refund_id": refund_result.refund_id,
        "phase": refund_result.phase.value,
        "amount_ngwee": refund_result.amount_ngwee,
        "ledger_transaction_ids": list(refund_result.ledger_transaction_ids),
    }
    if shipping_txn_id:
        updated["_return_shipping_ledger_txn_id"] = shipping_txn_id
    updated["_order_item_title"] = item.get("title_snapshot")
    return updated


def vendor_contest_lane1_return(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    vendor_owner_id: str,
) -> dict[str, Any]:
    """Vendor contests lane-1 return → dispute queue, no auto-refund."""
    return_row = _load_return_row(service_client, return_id)
    if int(return_row.get("lane", 0)) != 1:
        raise AppError(code="validation_error", message="Not a lane-1 return", http_status=409)
    if str(return_row.get("status")) != "requested":
        raise AppError(
            code="validation_error",
            message="Return is not awaiting vendor response",
            http_status=409,
            details={"status": return_row.get("status")},
        )

    _vendor, _item, order = _assert_vendor_owns_return(
        service_client,
        return_row=return_row,
        vendor_owner_id=vendor_owner_id,
    )
    order_id = str(order["id"])
    customer_id = str(order["customer_id"])
    evidence_paths = return_row.get("evidence_paths", [])
    if not isinstance(evidence_paths, list):
        evidence_paths = []

    _cas_update_return_status(
        service_client,
        return_id,
        expected_status="requested",
        new_status="rejected",
    )

    dispute_response = (
        service_client.client.table("disputes")
        .insert(
            {
                "order_id": order_id,
                "opener_user_id": customer_id,
                "evidence_paths": evidence_paths,
                "status": "open",
            }
        )
        .execute()
    )
    dispute_row = _single_row(dispute_response)
    if dispute_row is None:
        rows = _rows(dispute_response)
        dispute_row = rows[0] if rows else None
    if dispute_row is None or not dispute_row.get("id"):
        raise AppError(code="internal_error", message="Could not create dispute", http_status=500)

    updated = _load_return_row(service_client, return_id)
    updated["_dispute_id"] = str(dispute_row["id"])
    return updated


def list_vendor_pending_returns(
    service_client: ServiceRoleClient,
    *,
    vendor_owner_id: str,
) -> list[dict[str, Any]]:
    """List lane-1 returns awaiting vendor accept/contest."""
    vendor = _load_vendor_for_owner(service_client, vendor_owner_id)
    vendor_id = str(vendor["id"])

    orders_response = (
        service_client.client.table("orders")
        .select("id, customer_id, delivery_fee_ngwee, created_at, cod")
        .eq("vendor_id", vendor_id)
        .execute()
    )
    order_rows = _rows(orders_response)
    order_ids = {str(row["id"]) for row in order_rows}
    order_by_id = {str(row["id"]): row for row in order_rows}

    if not order_ids:
        return []

    items_response = service_client.client.table("order_items").select("*").execute()
    item_by_id = {
        str(row["id"]): row
        for row in _rows(items_response)
        if str(row.get("order_id")) in order_ids
    }

    gifts_by_parent: dict[str, list[dict[str, Any]]] = {}
    for gift in item_by_id.values():
        parent = gift.get("offer_parent_item_id")
        if gift.get("is_offer_gift") is True and isinstance(parent, str):
            qty = int(gift.get("qty") or 0)
            gifts_by_parent.setdefault(parent, []).append(
                {
                    "order_item_id": str(gift["id"]),
                    "qty": qty,
                    "title": gift.get("title_snapshot"),
                    "reference_value_ngwee": qty * int(gift.get("list_unit_price_ngwee") or 0),
                }
            )

    returns_response = (
        service_client.client.table("returns")
        .select("*")
        .eq("status", "requested")
        .eq("lane", 1)
        .execute()
    )
    pending: list[dict[str, Any]] = []
    for ret in _rows(returns_response):
        item = item_by_id.get(str(ret.get("order_item_id")))
        if item is None:
            continue
        order = order_by_id.get(str(item.get("order_id")))
        if order is None:
            continue
        pending.append(
            {
                "id": str(ret["id"]),
                "order_id": str(item["order_id"]),
                "order_item_id": str(item["id"]),
                "lane": 1,
                "status": str(ret["status"]),
                "fee_breakdown": ret.get("fee_breakdown", {}),
                "evidence_count": len(ret.get("evidence_paths") or []),
                "item_title": item.get("title_snapshot") or "Item",
                "item_qty": item.get("qty", 1),
                "created_at": ret.get("created_at"),
                "order_created_at": order.get("created_at"),
                "cod": _order_is_cod(order),
                "bundled_gifts": gifts_by_parent.get(str(item["id"]), []),
            }
        )
    pending.sort(key=lambda row: str(row.get("created_at", "")), reverse=True)
    return pending


_RETURN_REFUND_KEY = re.compile(r"^return-([0-9a-fA-F-]{36})(?:-refund)?$")


def _refund_states_by_return(service_client: ServiceRoleClient, *, order_id: str) -> dict[str, str]:
    """Best refund state per return on one order: ``completed`` beats other live states."""
    rows = _rows(
        service_client.client.table("refunds")
        .select("source_key, status")
        .eq("order_id", order_id)
        .execute()
    )
    states: dict[str, str] = {}
    for row in rows:
        match = _RETURN_REFUND_KEY.match(str(row.get("source_key") or ""))
        status = str(row.get("status") or "")
        if not match or status not in ACTIVE_REFUND_STATUSES:
            continue
        key = match.group(1)
        if states.get(key) != "completed":
            states[key] = status
    return states


def _buyer_visible_status(return_status: str, refund_status: str | None) -> str:
    """What the buyer sees for a return.

    A card or Mobile Money change-of-mind return refunds on the spot and its own row stays
    ``requested``, so reading it raw would say "waiting for the shop" after the money moved.
    A return still ``requested``/``approved`` with a live refund behind it reads as accepted
    (refund on its way) or, once the refund completed, refunded. A ``completed`` return whose
    refund is still pending or paying out reads as accepted too, never as refunded early.
    """
    if refund_status is None or return_status not in {"requested", "approved", "completed"}:
        return return_status
    if refund_status == "completed":
        return "completed"
    # A lane-1 online return is marked completed when the shop accepts, but its payout may
    # still be pending (or fail later), so "Refunded" waits for the refund itself.
    return "awaiting_hand_refund"


def list_customer_returns_for_order(
    service_client: ServiceRoleClient, *, order_id: str, customer_id: str
) -> list[dict[str, Any]]:
    """Returns on one order for its owner. 404 (same as missing) for anyone else."""
    try:
        UUID(order_id)
    except ValueError as exc:
        raise AppError(code="not_found", message="Order not found", http_status=404) from exc
    order = _load_order_row(service_client, order_id)
    if str(order.get("customer_id")) != customer_id:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    items = _rows(
        service_client.client.table("order_items").select("id").eq("order_id", order_id).execute()
    )
    item_ids = {str(row["id"]) for row in items}
    out: list[dict[str, Any]] = []
    if not item_ids:
        return []
    returns = (
        service_client.client.table("returns").select("*").in_("order_item_id", sorted(item_ids))
    )
    returns_rows = _rows(returns.execute())
    refunded_on: dict[str, str] = {}
    if returns_rows:
        recorded = _rows(
            service_client.client.table("return_hand_refunds")
            .select("return_id, refunded_on")
            .in_("return_id", [str(r["id"]) for r in returns_rows])
            .execute()
        )
        refunded_on = {str(r["return_id"]): str(r["refunded_on"]) for r in recorded}
    refund_states = _refund_states_by_return(service_client, order_id=order_id)
    for ret in returns_rows:
        breakdown = ret.get("fee_breakdown")
        total = breakdown.get("total_ngwee") if isinstance(breakdown, dict) else None
        out.append(
            {
                "id": str(ret["id"]),
                "order_item_id": str(ret["order_item_id"]),
                "lane": int(ret.get("lane") or 0),
                "status": _buyer_visible_status(
                    str(ret.get("status")), refund_states.get(str(ret["id"]))
                ),
                "refund_ngwee": total if isinstance(total, int) else 0,
                "hand_refund_date": refunded_on.get(str(ret["id"])),
            }
        )
    return out
