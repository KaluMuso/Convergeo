"""Dispute lifecycle service — open, respond, escalate, resolve with M08 ledger dispatch."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast

from app.errors import AppError
from app.services.db_chunk import fetch_all_in, fetch_all_rows
from app.services.disputes.state import (
    TERMINAL_STATUSES,
    ActorRole,
    DisputeEvent,
    DisputeStatus,
    DisputeTransitionError,
    ServiceRoleClient,
    load_dispute_by_order,
    load_dispute_snapshot,
    resolve_transition,
    transition_dispute,
    write_dispute_audit_log,
)
from app.services.escrow.release import evaluate_and_release, release_idempotency_key
from app.services.events.disputes_policy import (
    MISREPRESENTATION_KIND,
    assert_event_dispute_openable,
    organiser_respond_by,
)
from app.services.orders.audit import sql_literal
from app.services.payouts.gate import DISPUTE_REFUND_UNAVAILABLE_PAYOUTS_DISABLED
from app.services.refunds.config import load_restocking_fee_bps
from app.services.refunds.destination import resolve_operator_refund_destination
from app.services.refunds.execute import _coupon_share, ensure_refund_allowed, execute_refund
from app.services.refunds.math import compute_lane2_refund, restocking_fee_ngwee
from app.services.stock.claim import run_sql_script, sql_uuid

# Notes stored when the buyer sent no words of their own.
DEFAULT_OPEN_NOTE = "Customer opened dispute"
DEFAULT_NOT_DELIVERED_NOTE = "Customer reported order not delivered"

CustomerRail = Literal["mtn", "airtel", "zamtel"]
ResolveDecision = Literal["resolved_refund", "resolved_release", "resolved_partial"]

# Decisions that create a customer refund (ledger drain + customer payout row),
# keyed to the stable execute_refund idempotency key for that dispute.
_REFUND_IDEMPOTENCY_KEYS: dict[ResolveDecision, str] = {
    "resolved_refund": "dispute-{dispute_id}-refund",
    "resolved_partial": "dispute-{dispute_id}-partial",
}


@dataclass(frozen=True, slots=True)
class DisputeRecord:
    id: str
    order_id: str
    opener_user_id: str
    status: str
    evidence_paths: list[str]
    vendor_response: str | None
    admin_decision: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class OpenDisputeResult:
    dispute_id: str
    order_id: str
    status: str
    created: bool


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [cast(dict[str, Any], row) for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return cast(dict[str, Any], data)
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return cast(dict[str, Any], first)
    return None


def _serialize_dispute(row: dict[str, Any]) -> DisputeRecord:
    evidence = row.get("evidence_paths")
    paths = [str(path) for path in evidence] if isinstance(evidence, list) else []
    return DisputeRecord(
        id=str(row["id"]),
        order_id=str(row["order_id"]),
        opener_user_id=str(row["opener_user_id"]),
        status=str(row["status"]),
        evidence_paths=paths,
        vendor_response=(
            str(row["vendor_response"]) if row.get("vendor_response") is not None else None
        ),
        admin_decision=(
            str(row["admin_decision"]) if row.get("admin_decision") is not None else None
        ),
        created_at=str(row.get("created_at", "")),
        updated_at=str(row.get("updated_at", "")),
    )


def _load_dispute_row(service_client: ServiceRoleClient, dispute_id: str) -> DisputeRecord:
    response = (
        service_client.client.table("disputes")
        .select(
            "id, order_id, opener_user_id, status, evidence_paths, "
            "vendor_response, admin_decision, created_at, updated_at"
        )
        .eq("id", dispute_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Dispute not found", http_status=404)
    return _serialize_dispute(row)


def _load_order_row(service_client: ServiceRoleClient, order_id: str) -> dict[str, Any]:
    response = (
        service_client.client.table("orders")
        .select("id, customer_id, vendor_id, status")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return row


def _load_ticket_event_end(order_id: str) -> tuple[str, datetime]:
    order_sql = sql_uuid(order_id, "order_id")
    result = run_sql_script(
        f"""
SELECT e.id::text, max(ei.ends_at)::text
FROM public.order_items oi
JOIN public.order_item_tickets oit ON oit.order_item_id = oi.id
JOIN public.event_instances ei ON ei.id = oit.instance_id
JOIN public.events e ON e.id = ei.event_id
WHERE oi.order_id = {order_sql}
GROUP BY e.id
LIMIT 1;
"""
    )
    if not result.ok:
        raise RuntimeError(f"event dispute lookup failed: {result.error}")
    if not result.rows:
        raise AppError(
            code="event_dispute_not_ticket_order",
            message="Event disputes can only be opened on ticket orders",
            http_status=422,
            details={"message_key": "events.disputes.errors.notTicketOrder"},
        )
    parts = result.rows[0].split("|", 1)
    if len(parts) != 2 or not parts[1]:
        raise AppError(
            code="event_dispute_not_ticket_order",
            message="Event disputes can only be opened on ticket orders",
            http_status=422,
        )
    ends_at = datetime.fromisoformat(parts[1].replace("Z", "+00:00"))
    if ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=UTC)
    return parts[0], ends_at.astimezone(UTC)


def _assert_customer_owns_order(order_row: dict[str, Any], customer_id: str) -> None:
    if str(order_row.get("customer_id")) != customer_id:
        raise AppError(code="not_found", message="Order not found", http_status=404)


def _assert_vendor_owns_order(order_row: dict[str, Any], vendor_id: str) -> None:
    if str(order_row.get("vendor_id")) != vendor_id:
        raise AppError(code="not_found", message="Order not found", http_status=404)


def _order_item_total_ngwee(service_client: ServiceRoleClient, order_id: str) -> int:
    response = (
        service_client.client.table("order_items")
        .select("qty, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    total = 0
    for row in _rows(response):
        qty = row.get("qty", 0)
        unit = row.get("unit_price_ngwee", 0)
        if isinstance(qty, int) and isinstance(unit, int):
            total += qty * unit
    return total


def _lane2_return_transport_for_partial(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
    partial_refund_ngwee: int,
) -> int:
    response = (
        service_client.client.table("orders")
        .select("delivery_fee_ngwee, coupon_discount_ngwee, coupon_funder")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    delivery_row = _single_row(response)
    if delivery_row is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)

    # execute_refund refunds what the customer paid: items minus the coupon
    # share. Back-solve from that same figure or the executed amount drifts.
    full_items = _order_item_total_ngwee(service_client, order_id)
    coupon_share = _coupon_share(
        service_client,
        order=delivery_row,
        order_id=order_id,
        refunded_items_ngwee=full_items,
    )
    item_total = max(0, full_items - coupon_share.discount_ngwee)
    delivery_fee = int(delivery_row.get("delivery_fee_ngwee", 0))

    restocking_bps = load_restocking_fee_bps(service_client)
    restocking = restocking_fee_ngwee(item_ngwee=item_total, restocking_fee_bps=restocking_bps)
    outbound = max(0, delivery_fee)
    return_transport = item_total - outbound - restocking - partial_refund_ngwee
    if return_transport < 0:
        raise AppError(
            code="validation_error",
            message="Partial refund amount exceeds refundable balance",
            http_status=422,
            details={
                "partial_refund_ngwee": partial_refund_ngwee,
                "item_ngwee": item_total,
                "delivery_fee_ngwee": outbound,
                "restocking_fee_ngwee": restocking,
            },
        )

    preview = compute_lane2_refund(
        item_ngwee=item_total,
        outbound_delivery_ngwee=outbound,
        return_transport_ngwee=return_transport,
        restocking_fee_bps=restocking_bps,
    )
    if preview.refund_ngwee != partial_refund_ngwee:
        raise AppError(
            code="validation_error",
            message="Could not compute lane-2 partial refund split",
            http_status=422,
        )
    return return_transport


def open_dispute(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
    opener_user_id: str,
    evidence_paths: list[str] | None = None,
    note: str = DEFAULT_OPEN_NOTE,
    kind: str = "order",
) -> OpenDisputeResult:
    """Open a dispute for an order; idempotent when a non-terminal dispute already exists."""
    order_row = _load_order_row(service_client, order_id)
    _assert_customer_owns_order(order_row, opener_user_id)

    existing = load_dispute_by_order(service_client, order_id)
    if existing is not None and existing.status.value not in TERMINAL_STATUSES:
        return OpenDisputeResult(
            dispute_id=existing.id,
            order_id=order_id,
            status=existing.status.value,
            created=False,
        )

    paths = list(evidence_paths or [])
    insert_row: dict[str, Any] = {
        "order_id": order_id,
        "opener_user_id": opener_user_id,
        "evidence_paths": paths,
        "status": DisputeStatus.OPEN.value,
        "kind": kind if kind == MISREPRESENTATION_KIND else "order",
    }
    if kind == MISREPRESENTATION_KIND:
        event_id, ends_at = _load_ticket_event_end(order_id)
        assert_event_dispute_openable(ends_at=ends_at, kind=kind, evidence_paths=paths)
        insert_row["event_id"] = event_id
        insert_row["organiser_respond_by"] = organiser_respond_by().isoformat()
    response = service_client.client.table("disputes").insert(insert_row).execute()
    row = _single_row(response)
    if row is None:
        rows = _rows(response)
        row = rows[0] if rows else None
    if row is None or not row.get("id"):
        raise AppError(
            code="internal_error",
            message="Could not create dispute",
            http_status=500,
        )

    dispute_id = str(row["id"])
    write_dispute_audit_log(
        service_client,
        actor_id=opener_user_id,
        dispute_id=dispute_id,
        from_status="",
        to_status=DisputeStatus.OPEN.value,
        note=note,
    )
    try:
        from app.services.notifications.lifecycle import notify_dispute_opened

        notify_dispute_opened(dispute_id, order_id, client=service_client.client)
    except Exception:
        pass
    return OpenDisputeResult(
        dispute_id=dispute_id,
        order_id=order_id,
        status=DisputeStatus.OPEN.value,
        created=True,
    )


def vendor_respond(
    service_client: ServiceRoleClient,
    *,
    dispute_id: str,
    vendor_id: str,
    vendor_user_id: str,
    response_text: str,
    evidence_paths: list[str] | None = None,
) -> DisputeRecord:
    snapshot = load_dispute_snapshot(service_client, dispute_id)
    if snapshot is None:
        raise AppError(code="not_found", message="Dispute not found", http_status=404)

    order_row = _load_order_row(service_client, snapshot.order_id)
    _assert_vendor_owns_order(order_row, vendor_id)

    current = _load_dispute_row(service_client, dispute_id)
    merged_paths = list(current.evidence_paths)
    for path in evidence_paths or []:
        if path not in merged_paths:
            merged_paths.append(path)

    transition_dispute(
        service_client,
        dispute_id=dispute_id,
        event=DisputeEvent.VENDOR_RESPOND,
        actor_role=ActorRole.VENDOR,
        actor_id=vendor_user_id,
        note="Vendor submitted dispute response",
        extra_updates={
            "vendor_response": response_text,
            "evidence_paths": merged_paths,
        },
    )
    return _load_dispute_row(service_client, dispute_id)


def escalate_to_review(
    service_client: ServiceRoleClient,
    *,
    dispute_id: str,
    admin_user_id: str,
    note: str,
) -> DisputeRecord:
    transition_dispute(
        service_client,
        dispute_id=dispute_id,
        event=DisputeEvent.ESCALATE,
        actor_role=ActorRole.ADMIN,
        actor_id=admin_user_id,
        note=note,
    )
    return _load_dispute_row(service_client, dispute_id)


def _release_for_resolution(
    service_client: ServiceRoleClient, *, order_id: str, dispute_id: str
) -> None:
    """Release escrow to the vendor as part of resolving ``dispute_id``.

    The dispute is still ``under_review`` here (the terminal status is committed only
    after the money moves), and an open dispute holds every escrow release. Tell the
    release engine this dispute is the one being resolved, otherwise "Release to
    vendor" (and the partial-refund remainder) silently releases nothing. If the
    release is still not posted, raise so the dispute stays ``under_review`` and the
    admin can re-drive it, instead of recording a resolution that moved no money.
    """
    result = evaluate_and_release(service_client, order_id, resolving_dispute_id=dispute_id)
    # COD has no escrow to release and a fully refunded order has nothing left: both
    # are legitimate "nothing to release" outcomes, not a failed release.
    nothing_to_release = result.outcome == "not_eligible" and result.reason in (
        "cod_order",
        "order_refunded",
    )
    if result.outcome not in ("released", "already_released") and not nothing_to_release:
        raise AppError(
            code="dispute_release_not_posted",
            message="Escrow was not released to the vendor; the dispute stays under review",
            http_status=409,
            details={"outcome": result.outcome, "reason": result.reason},
        )


def _refuse_refund_after_release(
    service_client: ServiceRoleClient,
    *,
    order_id: str,
    decision: ResolveDecision,
) -> None:
    """Never pay the customer once escrow was already released to the vendor.

    A "release" decision posts the release BEFORE the terminal status is committed; if
    that commit then fails the dispute is still under review, and an admin choosing a
    refund next would pay the order twice (vendor + customer). Refuse instead. The one
    legitimate exception is re-driving a partial refund whose refund row already exists
    (the remainder release is what posted). Fails closed when the ledger cannot be read.
    """
    result = run_sql_script(
        f"""
SELECT
  EXISTS (SELECT 1 FROM public.ledger_transactions
          WHERE idempotency_key = {sql_literal(release_idempotency_key(order_id))})::text,
  EXISTS (SELECT 1 FROM public.refunds
          WHERE order_id = {sql_uuid(order_id, "order_id")})::text;
"""
    )
    if not result.ok or not result.rows:
        raise AppError(
            code="release_lookup_failed",
            message="Could not verify the escrow release state; try again",
            http_status=503,
        )
    released, has_refund = result.rows[0].split("|", 1)
    if released.strip() != "true":
        return
    if decision == "resolved_partial" and has_refund.strip() == "true":
        return
    raise AppError(
        code="dispute_release_already_posted",
        message="Escrow was already released to the vendor; a refund would pay the order twice",
        http_status=409,
    )


def resolve(
    service_client: ServiceRoleClient,
    *,
    dispute_id: str,
    admin_user_id: str,
    decision: ResolveDecision,
    admin_decision: str,
    customer_momo: str | None = None,
    customer_rail: CustomerRail = "mtn",
    partial_refund_ngwee: int | None = None,
    refund_idempotency_key: str | None = None,
) -> DisputeRecord:
    """Resolve a dispute and dispatch the matching M08 ledger outcome.

    A refund outcome pays only the verified destination for the order (the Mobile
    Money number that paid, else the SMS-confirmed phone; qa-1 #1194).
    ``customer_momo`` is an optional confirmation and ``customer_rail`` is ignored
    for refunds: neither can redirect the money.

    ``refund_idempotency_key`` (admin-only, optional) replaces the fixed
    ``dispute-{id}-refund|partial`` key. Use it to re-drive a refund whose previous
    attempt failed (execute_refund refuses to reuse a failed key, qa-1 #1221), after
    confirming no payout was sent for the failed attempt.
    """
    snapshot = load_dispute_snapshot(service_client, dispute_id)
    if snapshot is None:
        raise AppError(code="not_found", message="Dispute not found", http_status=404)

    event_map: dict[ResolveDecision, DisputeEvent] = {
        "resolved_refund": DisputeEvent.RESOLVE_REFUND,
        "resolved_release": DisputeEvent.RESOLVE_RELEASE,
        "resolved_partial": DisputeEvent.RESOLVE_PARTIAL,
    }
    event = event_map[decision]

    if decision == "resolved_partial":
        if partial_refund_ngwee is None or partial_refund_ngwee <= 0:
            raise AppError(
                code="validation_error",
                message="partial_refund_ngwee is required for partial resolution",
                http_status=422,
            )

    # Move money BEFORE committing the terminal status, so a thrown refund/release
    # leaves the dispute in `under_review` and re-drivable — not stuck resolved-but-
    # unpaid. Pre-check the guard here (transition_dispute re-checks + optimistic-locks
    # on commit); execute_refund threads this idempotency_key into post_transaction +
    # the payout reference and is backstopped by the refunds(source_key) partial unique
    # index (0065; the per-order unique index of 0032 was dropped), so a retry collapses
    # to one ledger drain + one payout. Distinct refunds on one order are bounded by the
    # cumulative paid-amount cap enforced inside execute_refund.
    if (
        resolve_transition(from_status=snapshot.status, event=event, actor_role=ActorRole.ADMIN)
        is None
    ):
        raise DisputeTransitionError(
            "Dispute cannot be resolved from its current state",
            from_status=snapshot.status.value,
            event=event.value,
            actor_role=ActorRole.ADMIN.value,
        )

    order_id = snapshot.order_id
    if decision in ("resolved_refund", "resolved_partial"):
        _refuse_refund_after_release(service_client, order_id=order_id, decision=decision)
    # Payout kill switch: a refund outcome (full or partial) creates ledger drains
    # and a pending customer payout that the sweeper would send once payouts are
    # enabled. Refuse BEFORE any write; release-to-vendor is unaffected.
    refund_key = _REFUND_IDEMPOTENCY_KEYS.get(decision)
    if refund_key is not None and refund_idempotency_key:
        refund_key = refund_idempotency_key
    refund_momo = ""
    refund_rail: CustomerRail = customer_rail
    if refund_key is not None:
        ensure_refund_allowed(
            service_client,
            order_id=order_id,
            idempotency_key=refund_key.format(dispute_id=dispute_id),
            surface="dispute_resolve",
            code=DISPUTE_REFUND_UNAVAILABLE_PAYOUTS_DISABLED,
        )
        # qa-1 #1194: pay only the verified destination; the request cannot redirect it.
        refund_momo, refund_rail = resolve_operator_refund_destination(
            service_client, order_id=order_id, requested_momo=customer_momo
        )

    if decision == "resolved_refund":
        assert refund_key is not None
        execute_refund(
            service_client=service_client,
            order_id=order_id,
            lane=1,
            customer_rail=refund_rail,
            customer_momo=refund_momo,
            dispute_id=dispute_id,
            override_service_booking_block=True,
            override_actor=admin_user_id,
            idempotency_key=refund_key.format(dispute_id=dispute_id),
        )
    elif decision == "resolved_release":
        _release_for_resolution(service_client, order_id=order_id, dispute_id=dispute_id)
    else:
        assert refund_key is not None
        return_transport = _lane2_return_transport_for_partial(
            service_client,
            order_id=order_id,
            partial_refund_ngwee=partial_refund_ngwee or 0,
        )
        refund_result = execute_refund(
            service_client=service_client,
            order_id=order_id,
            lane=2,
            return_transport_ngwee=return_transport,
            customer_rail=refund_rail,
            customer_momo=refund_momo,
            dispute_id=dispute_id,
            override_service_booking_block=True,
            override_actor=admin_user_id,
            idempotency_key=refund_key.format(dispute_id=dispute_id),
        )
        # Close the TOCTOU: execute_refund re-reads item/delivery/bps independently of
        # the back-solve snapshot. Assert the executed amount is exactly the admin
        # decision before committing the resolution (still re-drivable if this raises).
        if refund_result.amount_ngwee != partial_refund_ngwee:
            raise AppError(
                code="partial_refund_amount_drift",
                message="Executed partial refund did not match the decided amount",
                http_status=409,
                details={
                    "decided_ngwee": partial_refund_ngwee,
                    "executed_ngwee": refund_result.amount_ngwee,
                },
            )
        _release_for_resolution(service_client, order_id=order_id, dispute_id=dispute_id)

    transition_dispute(
        service_client,
        dispute_id=dispute_id,
        event=event,
        actor_role=ActorRole.ADMIN,
        actor_id=admin_user_id,
        note=admin_decision,
        extra_updates={"admin_decision": admin_decision},
    )

    return _load_dispute_row(service_client, dispute_id)


def get_dispute_for_party(
    service_client: ServiceRoleClient,
    *,
    dispute_id: str,
    user_id: str,
    is_admin: bool,
    vendor_id: str | None = None,
) -> DisputeRecord:
    record = _load_dispute_row(service_client, dispute_id)
    if is_admin:
        return record

    order_row = _load_order_row(service_client, record.order_id)
    customer_id = str(order_row.get("customer_id"))
    order_vendor_id = str(order_row.get("vendor_id"))

    if user_id == customer_id:
        return record
    if vendor_id is not None and vendor_id == order_vendor_id:
        return record

    raise AppError(code="not_found", message="Dispute not found", http_status=404)


def list_vendor_disputes(
    service_client: ServiceRoleClient,
    *,
    vendor_id: str,
) -> list[DisputeRecord]:
    orders = fetch_all_rows(
        lambda: service_client.client.table("orders").select("id").eq("vendor_id", vendor_id)
    )
    disputes = fetch_all_in(
        [str(row["id"]) for row in orders],
        lambda chunk: (
            service_client.client.table("disputes")
            .select(
                "id, order_id, opener_user_id, status, evidence_paths, "
                "vendor_response, admin_decision, created_at, updated_at"
            )
            .in_("order_id", chunk)
        ),
    )
    disputes.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    return [_serialize_dispute(row) for row in disputes]
