"""Customer confirm-received and report-problem endpoints (M09-P06)."""

from __future__ import annotations

import hashlib
import importlib
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, Protocol
from uuid import NAMESPACE_URL, uuid5

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.customer_orders import _variant_snapshot_of
from app.schemas.base import StrictModel
from app.services.listings.variants import snapshot_options
from app.services.offers.returns_guard import assert_not_offer_gift
from app.services.order_item_titles import display_title, resolve_missing_titles
from app.services.orders.state import (
    ActorRole,
    OrderEvent,
    OrderStatus,
    OrderTransitionError,
    transition_order,
)
from app.services.orders.support_request_alert import queue_support_request
from app.services.returns import lane1 as lane1_service
from fastapi import APIRouter, Depends
from pydantic import Field

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/orders",
    tags=["order-confirmation"],
    dependencies=[Depends(enforce_registered_policy)],
)
ORDER_EVIDENCE_BUCKET = "order-evidence"
MAX_EVIDENCE_BYTES = 10_485_760  # 10 MiB — matches config.toml bucket limit.
REPORT_WINDOW_HOURS = 48

ProblemCategory = Literal["faulty", "wrong", "not_delivered", "other"]
ReportRoute = Literal["lane1", "dispute", "support", "guidance"]


class _StorageServiceClient(Protocol):
    client: Any


class ConfirmReceivedResponse(StrictModel):
    order_id: str
    status: Literal["completed"]
    already_confirmed: bool


class ReportProblemRequest(StrictModel):
    category: ProblemCategory
    description: str = Field(min_length=1, max_length=2000)
    evidence_paths: list[str] = Field(default_factory=list, max_length=8)
    # Which item is faulty or wrong. Optional when the order has a single item.
    order_item_id: str | None = None


class ReportProblemResponse(StrictModel):
    order_id: str
    route: ReportRoute
    within_window: bool
    dispute_id: str | None = None
    return_id: str | None = None
    guidance_key: str | None = None


class EvidenceSignRequest(StrictModel):
    file_size_bytes: int = Field(ge=1)
    content_type: Literal[
        "image/jpeg",
        "image/png",
        "image/webp",
        "application/pdf",
    ]


class EvidenceSignResponse(StrictModel):
    bucket: str
    path: str
    token: str
    signed_url: str


def _evaluate_and_release(service_client: Any, order_id: str) -> None:
    """Fire escrow release (M08-P08). No-op if the engine is unmerged; failures are
    swallowed (the M08-P08 hourly release-job sweeper retries buyer-confirmed orders)."""
    try:
        release_module = importlib.import_module("app.services.escrow.release")
    except ModuleNotFoundError:
        return
    evaluate_and_release = getattr(release_module, "evaluate_and_release", None)
    if not callable(evaluate_and_release):
        return
    try:
        # M08-P08 signature: evaluate_and_release(service_client, order_id, *, now).
        evaluate_and_release(service_client, order_id)
    except Exception:
        logger.warning(
            "inline escrow release after confirm-received failed; sweeper will retry",
            extra={"order_id": order_id},
            exc_info=True,
        )


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _load_order_row(service_client: _StorageServiceClient, order_id: str) -> dict[str, Any] | None:
    response = (
        service_client.client.table("orders")
        .select("id, customer_id, status, fulfilment, checkout_group_id")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    return _single_row(response)


def _assert_customer_owns_order(
    order_row: dict[str, Any] | None,
    customer_id: str,
) -> dict[str, Any]:
    if order_row is None or str(order_row.get("customer_id")) != customer_id:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return order_row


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


def _load_delivered_at(service_client: _StorageServiceClient, order_id: str) -> datetime | None:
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


def _extract_signed_upload(result: Any, *, path: str) -> tuple[str, str]:
    def _get(key_snake: str, key_camel: str) -> str | None:
        if isinstance(result, dict):
            value = result.get(key_snake, result.get(key_camel))
        else:
            value = getattr(result, key_snake, None) or getattr(result, key_camel, None)
        return value if isinstance(value, str) and value else None

    signed_url = _get("signed_url", "signedUrl")
    token = _get("token", "token")
    if not signed_url or not token:
        raise AppError(
            code="storage_error",
            message="Storage did not return a usable signed upload URL",
            http_status=502,
            details={"path": path},
        )
    return signed_url, token


def _content_extension(content_type: str) -> str:
    return {
        "image/jpeg": "jpg",
        "image/png": "png",
        "image/webp": "webp",
        "application/pdf": "pdf",
    }[content_type]


def _assert_evidence_path_owned(path: str, *, customer_id: str, order_id: str) -> None:
    expected_prefix = f"orders/{customer_id}/{order_id}/"
    normalized = path.replace("\\", "/").lstrip("/")
    if not normalized.startswith(expected_prefix) or ".." in normalized:
        raise AppError(
            code="validation_error",
            message="Evidence path must belong to this order",
            http_status=422,
            details={"path": path},
        )


CATEGORY_LABELS: dict[str, str] = {
    "faulty": "Item is faulty",
    "wrong": "Wrong item",
    "not_delivered": "Not delivered",
    "other": "Something else",
}


def _order_item_ids(service_client: _StorageServiceClient, order_id: str) -> list[str]:
    response = (
        service_client.client.table("order_items").select("id").eq("order_id", order_id).execute()
    )
    return [str(row["id"]) for row in _rows(response) if row.get("id")]


def _item_line(
    service_client: _StorageServiceClient, order_id: str, item_id: str, note: str
) -> str:
    """One line for support: the item's name, size/colour, gift mark and why a person is needed."""
    rows = _rows(
        service_client.client.table("order_items")
        .select("id, title_snapshot, is_offer_gift, order_item_products(variant_snapshot)")
        .eq("order_id", order_id)
        .eq("id", item_id)
        .execute()
    )
    if not rows:
        return f"Item: Item ({note})"
    row = rows[0]
    resolved = resolve_missing_titles(service_client.client, rows)
    title = (display_title(row, resolved) or "Item")[:200]
    options = snapshot_options(_variant_snapshot_of(row))
    if options:
        title += " (" + ", ".join(f"{o['group']}: {o['value']}" for o in options)[:80] + ")"
    if row.get("is_offer_gift") is True:
        title += " [free gift]"
    return f"Item: {title} ({note})"


def _send_to_support(
    *,
    order_id: str,
    category: ProblemCategory,
    description: str,
    evidence_paths: list[str],
    item_id: str | None = None,
    item_line: str | None = None,
) -> None:
    # Stable per (order, kind, item, words): a double tap or retry is the same report, so
    # support is emailed once. A different report on the same order is a new one.
    digest = hashlib.sha256(description.strip().encode("utf-8")).hexdigest()
    seed = f"report:{order_id}:{category}:{digest}"
    if item_id is not None:
        seed = f"report:{order_id}:{category}:{item_id}:{digest}"
    # The item and why a person is needed come first; the buyer's own words follow unchanged.
    words = f"{item_line}\n\n{description}" if item_line else description
    queue_support_request(
        request_id=str(uuid5(NAMESPACE_URL, seed)),
        order_id=order_id,
        category_label=CATEGORY_LABELS[category],
        description=words,
        evidence_count=len(evidence_paths),
    )


def _create_dispute(
    service_client: _StorageServiceClient,
    *,
    order_id: str,
    customer_id: str,
    description: str,
    evidence_paths: list[str],
) -> str:
    from app.services.disputes.service import DEFAULT_NOT_DELIVERED_NOTE, open_dispute

    result = open_dispute(
        service_client,
        order_id=order_id,
        opener_user_id=customer_id,
        evidence_paths=evidence_paths,
        note=description.strip() or DEFAULT_NOT_DELIVERED_NOTE,
    )
    return result.dispute_id


@router.post("/{order_id}/confirm-received", response_model=ConfirmReceivedResponse)
async def confirm_received(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_StorageServiceClient, Depends(get_supabase_client)],
) -> ConfirmReceivedResponse:
    order_row = _assert_customer_owns_order(
        _load_order_row(service_client, order_id),
        current_user.id,
    )
    status = str(order_row["status"])

    if status == OrderStatus.COMPLETED.value:
        return ConfirmReceivedResponse(
            order_id=order_id,
            status="completed",
            already_confirmed=True,
        )

    if status != OrderStatus.DELIVERED.value:
        raise AppError(
            code="order_invalid_transition",
            message="Order cannot be confirmed from its current status",
            http_status=409,
            details={"status": status},
        )

    try:
        transition_order(
            order_id=order_id,
            event=OrderEvent.CONFIRM_RECEIVED,
            actor_role=ActorRole.CUSTOMER,
            actor_id=current_user.id,
            note="Customer confirmed receipt",
        )
    except OrderTransitionError:
        refreshed = _load_order_row(service_client, order_id)
        if refreshed and str(refreshed.get("status")) == OrderStatus.COMPLETED.value:
            return ConfirmReceivedResponse(
                order_id=order_id,
                status="completed",
                already_confirmed=True,
            )
        raise

    _evaluate_and_release(service_client, order_id)
    return ConfirmReceivedResponse(
        order_id=order_id,
        status="completed",
        already_confirmed=False,
    )


REASON_RETURN_OPEN = "a return was already started for this item"
REASON_IN_DISPUTE = "item is part of a dispute, a person decides"
REASON_GIFT = "free gift, cannot be returned on its own"
REASON_SERVICE = "bundle service line, cancelled or disputed rather than returned"


def _why_a_person_must_handle(service_client: _StorageServiceClient, item_id: str) -> str | None:
    """Why this item cannot start a return, or None when it can. Never refuses the buyer."""
    try:
        assert_not_offer_gift(service_client, item_id)
    except AppError as exc:
        if exc.code == "returns.offer_gift_not_returnable":
            return REASON_GIFT
        if exc.code == "returns.offer_service_not_returnable":
            return REASON_SERVICE
        raise
    if lane1_service.item_has_open_return(service_client, item_id):
        return REASON_RETURN_OPEN
    return None


@router.post("/{order_id}/report-problem", response_model=ReportProblemResponse)
async def report_problem(
    order_id: str,
    body: ReportProblemRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_StorageServiceClient, Depends(get_supabase_client)],
) -> ReportProblemResponse:
    order_row = _assert_customer_owns_order(
        _load_order_row(service_client, order_id),
        current_user.id,
    )
    status = str(order_row["status"])
    reportable_statuses = {
        OrderStatus.SHIPPED.value,
        OrderStatus.DELIVERED.value,
        OrderStatus.COMPLETED.value,
    }
    if status not in reportable_statuses:
        raise AppError(
            code="validation_error",
            message="Problems can only be reported after the order has shipped",
            http_status=409,
            details={"status": status},
        )

    for path in body.evidence_paths:
        _assert_evidence_path_owned(path, customer_id=current_user.id, order_id=order_id)

    delivered_at = _load_delivered_at(service_client, order_id)
    within_window = _within_report_window(delivered_at)

    if body.category == "not_delivered":
        dispute_id = _create_dispute(
            service_client,
            order_id=order_id,
            customer_id=current_user.id,
            description=body.description,
            evidence_paths=body.evidence_paths,
        )
        return ReportProblemResponse(
            order_id=order_id,
            route="dispute",
            within_window=within_window,
            dispute_id=dispute_id,
        )

    if body.category == "other":
        _send_to_support(
            order_id=order_id,
            category=body.category,
            description=body.description,
            evidence_paths=body.evidence_paths,
        )
        return ReportProblemResponse(
            order_id=order_id,
            route="support",
            within_window=within_window,
        )

    # faulty / wrong: a real return (the shop is told), only inside the 48h window.
    if within_window:
        item_ids = _order_item_ids(service_client, order_id)
        if body.order_item_id is not None and body.order_item_id not in item_ids:
            raise AppError(code="not_found", message="Order item not found", http_status=404)
        chosen = body.order_item_id or (item_ids[0] if len(item_ids) == 1 else None)
        if chosen is None:
            # Several items and none picked: never drop the report, a person sorts it out.
            _send_to_support(
                order_id=order_id,
                category=body.category,
                description=body.description,
                evidence_paths=body.evidence_paths,
            )
            return ReportProblemResponse(
                order_id=order_id,
                route="support",
                within_window=True,
            )
        if not body.evidence_paths:
            # A return needs a photo; a report without one still reaches a person, with the item.
            _send_to_support(
                order_id=order_id,
                category=body.category,
                description=body.description,
                evidence_paths=body.evidence_paths,
                item_id=chosen,
                item_line=_item_line(service_client, order_id, chosen, "no photo sent"),
            )
            return ReportProblemResponse(
                order_id=order_id,
                route="support",
                within_window=True,
            )
        why = _why_a_person_must_handle(service_client, chosen)
        if why is None:
            try:
                row = lane1_service.create_lane1_return(
                    service_client,
                    order_item_id=chosen,
                    customer_id=current_user.id,
                    evidence_paths=body.evidence_paths,
                )
            except AppError as exc:
                if exc.code == "return_item_in_dispute":
                    # A dispute covers this item: the report goes to a person, never an error.
                    why = REASON_IN_DISPUTE
                # Two taps at once: the other one filed the return between our check and ours.
                elif exc.http_status != 409 or not lane1_service.item_has_open_return(
                    service_client, chosen
                ):
                    raise
                else:
                    why = REASON_RETURN_OPEN
            else:
                return ReportProblemResponse(
                    order_id=order_id,
                    route="lane1",
                    within_window=True,
                    guidance_key="report.guidance.lane1",
                    return_id=str(row["id"]),
                )
        # A free gift, a bundle service line, or an item with a return already open cannot
        # start a return, but the buyer's report still reaches a person, never an error.
        _send_to_support(
            order_id=order_id,
            category=body.category,
            description=body.description,
            evidence_paths=body.evidence_paths,
            item_id=chosen,
            item_line=_item_line(service_client, order_id, chosen, why),
        )
        return ReportProblemResponse(
            order_id=order_id,
            route="support",
            within_window=True,
        )

    return ReportProblemResponse(
        order_id=order_id,
        route="guidance",
        within_window=False,
        guidance_key="report.guidance.expired",
    )


@router.post("/{order_id}/evidence/sign", response_model=EvidenceSignResponse)
async def sign_order_evidence_upload(
    order_id: str,
    body: EvidenceSignRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_StorageServiceClient, Depends(get_supabase_client)],
) -> EvidenceSignResponse:
    _assert_customer_owns_order(_load_order_row(service_client, order_id), current_user.id)

    if body.file_size_bytes > MAX_EVIDENCE_BYTES:
        raise AppError(
            code="file_too_large",
            message="Evidence file exceeds the maximum allowed upload size",
            http_status=400,
            details={"file_size_bytes": body.file_size_bytes, "max_bytes": MAX_EVIDENCE_BYTES},
        )

    extension = _content_extension(body.content_type)
    path = f"orders/{current_user.id}/{order_id}/evidence-{int(time.time())}.{extension}"

    try:
        result = service_client.client.storage.from_(
            ORDER_EVIDENCE_BUCKET
        ).create_signed_upload_url(path)
    except Exception as exc:  # noqa: BLE001
        raise AppError(
            code="storage_error",
            message="Could not create a signed upload URL",
            http_status=502,
            details={"path": path},
        ) from exc

    signed_url, token = _extract_signed_upload(result, path=path)
    return EvidenceSignResponse(
        bucket=ORDER_EVIDENCE_BUCKET,
        path=path,
        token=token,
        signed_url=signed_url,
    )
