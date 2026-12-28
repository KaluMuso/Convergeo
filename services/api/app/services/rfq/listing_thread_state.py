"""Listing RFQ thread status — guarded transitions with audit_log rows.

Status on ``rfq_threads`` for product (Class E) listings must not be mutated via raw
``.update({"status": ...})`` in routers. Call :func:`accept_quoted_for_customer` or
:func:`transition_status` instead (project convention #4).
"""

from __future__ import annotations

from typing import Any, Final, Literal, Protocol

from app.errors import AppError

TABLE: Final = "rfq_threads"

STATUS_PENDING: Final = "pending"
STATUS_QUOTED: Final = "quoted"
STATUS_ACCEPTED: Final = "accepted"
STATUS_REJECTED: Final = "rejected"

ALLOWED_TRANSITIONS: Final[frozenset[tuple[str, str]]] = frozenset(
    {
        (STATUS_PENDING, STATUS_QUOTED),
        (STATUS_QUOTED, STATUS_QUOTED),
        (STATUS_PENDING, STATUS_REJECTED),
        (STATUS_QUOTED, STATUS_REJECTED),
        (STATUS_QUOTED, STATUS_ACCEPTED),
    }
)

AUDIT_ACTION: Final = "rfq_thread.transition"
ENTITY_TYPE: Final = "rfq_thread"


class ServiceRoleClient(Protocol):
    def table(self, name: str) -> Any: ...


def rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def transition_status(
    service_client: ServiceRoleClient,
    *,
    thread: dict[str, Any],
    to_status: str,
    actor_id: str,
    reason: str,
    expected_customer_id: str | None = None,
) -> dict[str, Any]:
    """Guarded, audited status move with optimistic locking on the current status."""
    from_status = str(thread.get("status") or "")
    if from_status == to_status:
        return thread
    if (from_status, to_status) not in ALLOWED_TRANSITIONS:
        raise AppError(
            code="rfq.invalid_transition",
            message=f"RFQ cannot move from {from_status} to {to_status}",
            http_status=409,
            details={"from_status": from_status, "to_status": to_status},
        )
    if to_status == STATUS_ACCEPTED:
        if thread.get("listing_id") is None:
            raise AppError(
                code="rfq.no_listing",
                message="Only listing RFQs can be accepted into cart",
                http_status=422,
                details={},
            )
        if expected_customer_id is None:
            raise AppError(
                code="rfq.forbidden",
                message="Customer identity required to accept a quote",
                http_status=403,
                details={},
            )
        if str(thread.get("customer_id")) != expected_customer_id:
            raise AppError(
                code="rfq.forbidden",
                message="Only the RFQ customer may accept this quote",
                http_status=403,
                details={},
            )

    thread_id = str(thread["id"])
    claim = (
        service_client.table(TABLE)
        .update({"status": to_status})
        .eq("id", thread_id)
        .eq("status", from_status)
    )
    if to_status == STATUS_ACCEPTED:
        # A re-quote leaves the status at "quoted", so the price is part of the claim:
        # the customer accepts the figure they were shown or nothing.
        claim = claim.eq("quote_price_ngwee", thread.get("quote_price_ngwee"))
    updated = rows(claim.execute())
    if not updated:
        raise AppError(
            code="rfq.status_conflict",
            message="RFQ status changed concurrently",
            http_status=409,
            details={"thread_id": thread_id},
        )
    try:
        _write_audit(
            service_client,
            thread_id=thread_id,
            actor_id=actor_id,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
        )
    except Exception:
        # No unaudited transition: put the status back so the caller can retry.
        service_client.table(TABLE).update({"status": from_status}).eq("id", thread_id).eq(
            "status", to_status
        ).execute()
        raise
    return updated[0]


def _write_audit(
    service_client: ServiceRoleClient,
    *,
    thread_id: str,
    actor_id: str,
    from_status: str,
    to_status: str,
    reason: str,
) -> None:
    audit = rows(
        service_client.table("audit_log")
        .insert(
            {
                "actor": actor_id,
                "action": AUDIT_ACTION,
                "entity_type": ENTITY_TYPE,
                "entity_id": thread_id,
                "before": {"status": from_status},
                "after": {"status": to_status, "reason": reason},
            }
        )
        .execute()
    )
    if not audit:
        raise AppError(
            code="audit_write_failed",
            message="Failed to persist RFQ thread audit_log row",
            http_status=500,
            details={},
        )


def accept_quoted_for_customer(
    service_client: ServiceRoleClient,
    *,
    thread: dict[str, Any],
    customer_id: str,
    reason: Literal["cart_accept"] = "cart_accept",
) -> dict[str, Any]:
    """Move ``quoted`` → ``accepted`` when the customer accepts into cart."""
    return transition_status(
        service_client,
        thread=thread,
        to_status=STATUS_ACCEPTED,
        actor_id=customer_id,
        reason=reason,
        expected_customer_id=customer_id,
    )


def release_accept(
    service_client: ServiceRoleClient,
    *,
    thread_id: str,
    customer_id: str,
) -> None:
    """Undo an accept whose cart line could not be written, so the quote can be retried."""
    updated = rows(
        service_client.table(TABLE)
        .update({"status": STATUS_QUOTED})
        .eq("id", thread_id)
        .eq("status", STATUS_ACCEPTED)
        .execute()
    )
    if updated:
        _write_audit(
            service_client,
            thread_id=thread_id,
            actor_id=customer_id,
            from_status=STATUS_ACCEPTED,
            to_status=STATUS_QUOTED,
            reason="cart_write_failed",
        )
