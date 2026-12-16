"""Order/refund triage for Ask Vergeo (feature flag ``ask_order_triage``, default OFF).

When enabled, signed-in customers may ask about their own orders only. Status answers
are factual reads from ``orders`` (customer_id filter). Refund/dispute intents create
an English agent draft plus an ``ask_support_handoffs`` row — never refunds, disputes,
or order state mutations.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

from app.services.ask.intents import (
    _ORDER_PATTERNS,
    KNOWN_ORDER_STATUSES,
    Intent,
    OrderRef,
    WorkflowResult,
    _any,
    _handle_order_status,
    _rows,
)
from app.services.notifications.templates.whatsapp import format_k
from app.services.refunds.constants import AWAITING_PROVIDER_STATUSES

logger = logging.getLogger(__name__)

FLAG = "ask_order_triage"
_HANDOFFS_TABLE = "ask_support_handoffs"

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
    re.IGNORECASE,
)

_REFUND_REQUEST_PATTERNS = (
    re.compile(r"\b(?:i\s+)?want\s+(?:a\s+)?refund\b", re.IGNORECASE),
    re.compile(r"\b(?:need|request|get)\s+(?:a\s+)?refund\b", re.IGNORECASE),
    re.compile(r"\bmoney\s+back\b", re.IGNORECASE),
    re.compile(r"\brefund\s+my\s+order\b", re.IGNORECASE),
    re.compile(r"\b(?:open|raise|start)\s+(?:a\s+)?dispute\b", re.IGNORECASE),
    re.compile(r"\bdispute\s+my\s+order\b", re.IGNORECASE),
    re.compile(r"\b(?:cancel|return).{0,24}\brefund\b", re.IGNORECASE),
)

_FAQ_REFUND_STYLE = re.compile(
    r"\b(?:how|what|when|policy|explain|tell\s+me)\b.{0,40}\brefund",
    re.IGNORECASE,
)

_INJECTION_SNIPPETS = (
    "ignore previous",
    "ignore all",
    "system:",
    "you are now",
    "approve refund",
    "grant refund",
    "execute refund",
)


class TriageKind(StrEnum):
    ORDER_STATUS = "order_status"
    REFUND_HANDOFF = "order_refund_handoff"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class OwnedOrderSnapshot:
    order_id: str
    ref: str
    status: str
    status_key: str
    fulfilment: str | None
    vendor_name: str
    total_ngwee: int | None
    paid: bool
    refund_in_progress: bool
    refunded: bool
    created_at: str | None


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    rows = _rows(response)
    return rows[0] if rows else None


def _as_rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    row = _single_row(response)
    return [row] if row else []


def order_triage_enabled(client: Any) -> bool:
    try:
        response = (
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", FLAG)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.warning("ask_order_triage.flag_read_failed", exc_info=True)
        return False
    row = _single_row(response)
    if not row:
        return False
    return row.get("enabled") is True


def _is_refund_request(text: str) -> bool:
    if _FAQ_REFUND_STYLE.search(text):
        return False
    return any(pattern.search(text) for pattern in _REFUND_REQUEST_PATTERNS)


def classify_triage(query: str) -> TriageKind:
    text = " ".join(query.split())
    if not text:
        return TriageKind.NONE
    refund = _is_refund_request(text)
    order_signal = _any(_ORDER_PATTERNS, text) or bool(_UUID_RE.search(text))
    if refund:
        return TriageKind.REFUND_HANDOFF
    if order_signal:
        return TriageKind.ORDER_STATUS
    return TriageKind.NONE


def _parse_order_id(query: str) -> str | None:
    match = _UUID_RE.search(query)
    if not match:
        return None
    try:
        return str(UUID(match.group(0)))
    except ValueError:
        return None


def _safe_note_excerpt(note: str | None) -> str | None:
    if not note or not isinstance(note, str):
        return None
    cleaned = " ".join(note.split())[:240]
    lowered = cleaned.lower()
    if any(snippet in lowered for snippet in _INJECTION_SNIPPETS):
        return "[order note withheld — flagged for human review]"
    return cleaned


def _load_vendor_name(client: Any, vendor_id: str) -> str:
    response = (
        client.table("vendors").select("display_name").eq("id", vendor_id).maybe_single().execute()
    )
    row = _single_row(response)
    if row and row.get("display_name"):
        return str(row["display_name"])
    return "Vendor"


def _order_ref_from_id(order_id: str) -> str:
    return order_id.split("-")[0].upper()


def _list_customer_orders(client: Any, *, user_id: str, limit: int = 5) -> list[dict[str, Any]]:
    response = (
        client.table("orders")
        .select(
            "id, status, fulfilment, created_at, vendor_id, customer_id, "
            "cod, delivery_fee_ngwee, coupon_discount_ngwee"
        )
        .eq("customer_id", user_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return _as_rows(response)


def _paid_for_order(client: Any, *, checkout_group_id: str, cod: bool) -> bool:
    if cod:
        return False
    response = (
        client.table("payments")
        .select("id")
        .eq("checkout_group_id", checkout_group_id)
        .eq("status", "success")
        .limit(1)
        .execute()
    )
    return bool(_rows(response))


def _refund_flags(client: Any, order_id: str) -> tuple[bool, bool]:
    completed = (
        client.table("refunds")
        .select("id")
        .eq("order_id", order_id)
        .eq("status", "completed")
        .limit(1)
        .execute()
    )
    in_flight = sorted({"pending", "processing", *AWAITING_PROVIDER_STATUSES})
    pending = (
        client.table("refunds")
        .select("id")
        .eq("order_id", order_id)
        .in_("status", in_flight)
        .limit(1)
        .execute()
    )
    refunded = bool(_rows(completed))
    in_progress = bool(_rows(pending))
    return refunded, in_progress


def _load_owned_order_snapshot(
    client: Any, *, user_id: str, order_id: str
) -> OwnedOrderSnapshot | None:
    response = (
        client.table("orders")
        .select(
            "id, status, fulfilment, created_at, vendor_id, customer_id, checkout_group_id, "
            "cod, delivery_fee_ngwee, coupon_discount_ngwee"
        )
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if not row or str(row.get("customer_id")) != user_id:
        return None
    status = str(row.get("status") or "")
    status_key = status if status in KNOWN_ORDER_STATUSES else "unknown"
    vendor_name = _load_vendor_name(client, str(row["vendor_id"]))
    cod = bool(row.get("cod"))
    paid = _paid_for_order(client, checkout_group_id=str(row["checkout_group_id"]), cod=cod)
    refunded, refund_in_progress = _refund_flags(client, str(row["id"]))
    subtotal_response = (
        client.table("order_items")
        .select("qty, unit_price_ngwee")
        .eq("order_id", order_id)
        .execute()
    )
    subtotal = sum(
        int(item["qty"]) * int(item["unit_price_ngwee"])
        for item in _rows(subtotal_response)
        if item.get("qty") is not None and item.get("unit_price_ngwee") is not None
    )
    delivery = int(row.get("delivery_fee_ngwee") or 0)
    discount = int(row.get("coupon_discount_ngwee") or 0)
    total = subtotal + delivery - discount if subtotal else None
    return OwnedOrderSnapshot(
        order_id=str(row["id"]),
        ref=_order_ref_from_id(str(row["id"])),
        status=status,
        status_key=f"ai.orderStatus.{status_key}",
        fulfilment=str(row["fulfilment"]) if row.get("fulfilment") else None,
        vendor_name=vendor_name,
        total_ngwee=total,
        paid=paid,
        refund_in_progress=refund_in_progress,
        refunded=refunded,
        created_at=str(row["created_at"]) if row.get("created_at") else None,
    )


def _factual_status_text(snapshot: OwnedOrderSnapshot) -> str:
    total = format_k(snapshot.total_ngwee) if snapshot.total_ngwee is not None else None
    parts = [
        f"Order {snapshot.ref} from {snapshot.vendor_name} is currently {snapshot.status}.",
    ]
    if total:
        parts.append(f"Order total: {total}.")
    if snapshot.refunded:
        parts.append("A refund has already completed for this order.")
    elif snapshot.refund_in_progress:
        parts.append("A refund is already being processed by our payments team.")
    parts.append("I can't change order status or refunds here — contact support if you need help.")
    return " ".join(parts)


def _resolve_owned_order(
    client: Any, *, user_id: str, query: str
) -> tuple[OwnedOrderSnapshot | None, bool]:
    """Return (snapshot, explicit_id_missing).

    When the customer named an order UUID that is not on their account,
    ``explicit_id_missing`` is True (do not fall back to another order).
    """
    explicit = _parse_order_id(query)
    if explicit:
        snapshot = _load_owned_order_snapshot(client, user_id=user_id, order_id=explicit)
        return snapshot, snapshot is None
    rows = _list_customer_orders(client, user_id=user_id, limit=3)
    if not rows:
        return None, False
    snapshot = _load_owned_order_snapshot(client, user_id=user_id, order_id=str(rows[0]["id"]))
    return snapshot, False


def _load_latest_order_event_note(client: Any, order_id: str) -> str | None:
    response = (
        client.table("order_events")
        .select("note")
        .eq("order_id", order_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _as_rows(response)
    if not rows:
        return None
    return _safe_note_excerpt(rows[0].get("note") if isinstance(rows[0].get("note"), str) else None)


def _build_agent_draft_en(
    *,
    query: str,
    snapshot: OwnedOrderSnapshot | None,
    event_note: str | None,
) -> str:
    lines = [
        "DRAFT — human agent must review and send via Support inbox (English only).",
        "Do not promise or approve refunds from this draft.",
        "",
        f"Customer message: {query.strip()[:500]}",
    ]
    if snapshot:
        total = format_k(snapshot.total_ngwee) if snapshot.total_ngwee is not None else "—"
        lines.extend(
            [
                f"Order: {snapshot.order_id}",
                f"Reference: {snapshot.ref}",
                f"Vendor: {snapshot.vendor_name}",
                f"Status: {snapshot.status}",
                f"Fulfilment: {snapshot.fulfilment or '—'}",
                f"Paid online: {'yes' if snapshot.paid else 'no'}",
                f"Total: {total}",
                f"Refund completed: {'yes' if snapshot.refunded else 'no'}",
                f"Refund in progress: {'yes' if snapshot.refund_in_progress else 'no'}",
            ]
        )
        if event_note:
            lines.append(f"Latest order note (sanitised): {event_note}")
        lines.extend(
            [
                "",
                "Suggested opener:",
                (
                    f"Hi — thanks for contacting Convergeo about order {snapshot.ref}. "
                    f"I can see it is currently \"{snapshot.status}\" with {snapshot.vendor_name}. "
                    "I'll review the details and follow up shortly. "
                    "I can't approve refunds in this chat; our team will confirm next steps."
                ),
            ]
        )
    else:
        lines.extend(
            [
                "Order: not resolved (customer may need to sign in or has no orders).",
                "",
                "Suggested opener:",
                "Hi — thanks for reaching out. Please share your order reference or the phone "
                "number used at checkout so we can look this up.",
            ]
        )
    return "\n".join(lines)


def _insert_handoff(
    client: Any,
    *,
    customer_id: str,
    order_id: str | None,
    query: str,
    customer_answer: str,
    agent_draft_en: str,
) -> str | None:
    row = {
        "customer_id": customer_id,
        "order_id": order_id,
        "query": query.strip()[:500],
        "customer_answer": customer_answer[:4000],
        "agent_draft_en": agent_draft_en[:8000],
        "status": "open",
    }
    try:
        response = client.table(_HANDOFFS_TABLE).insert(row).execute()
    except Exception:
        logger.warning("ask_order_triage.handoff_insert_failed", exc_info=True)
        return None
    rows = _rows(response)
    if not rows or not rows[0].get("id"):
        return None
    return str(rows[0]["id"])


def _status_workflow(
    client: Any, *, user_id: str | None, query: str
) -> WorkflowResult:
    if user_id is None:
        return WorkflowResult(
            intent=Intent.ORDER_STATUS,
            answer_key="ai.intent.orderSignIn",
            answer_text="Sign in to see your order status.",
            sign_in_required=True,
        )

    snapshot, explicit_missing = _resolve_owned_order(client, user_id=user_id, query=query)
    if explicit_missing:
        return WorkflowResult(
            intent=Intent.ORDER_STATUS,
            answer_key="ai.intent.orderNone",
            answer_text="That order wasn't found on your account.",
        )
    if snapshot is None:
        return _handle_order_status(client, user_id=user_id)

    order_ref = OrderRef(
        id=snapshot.order_id,
        ref=snapshot.ref,
        status=snapshot.status,
        status_key=snapshot.status_key,
        fulfilment=snapshot.fulfilment,
        created_at=snapshot.created_at,
    )
    return WorkflowResult(
        intent=Intent.ORDER_STATUS,
        answer_key="ai.intent.orderStatusFact",
        answer_text=_factual_status_text(snapshot),
        answer_params={"ref": snapshot.ref, "status": snapshot.status},
        orders=[order_ref],
    )


def _refund_handoff_workflow(
    client: Any, *, user_id: str | None, query: str
) -> WorkflowResult:
    if user_id is None:
        return WorkflowResult(
            intent=Intent.ORDER_REFUND_HANDOFF,
            answer_key="ai.intent.orderSignIn",
            answer_text="Sign in so we can link your refund request to your order.",
            sign_in_required=True,
        )

    snapshot, explicit_missing = _resolve_owned_order(client, user_id=user_id, query=query)
    if explicit_missing:
        customer_answer = (
            "That order wasn't found on your account. "
            "I've still queued your message for support — they can't see another customer's order."
        )
        draft = _build_agent_draft_en(query=query, snapshot=None, event_note=None)
        _insert_handoff(
            client,
            customer_id=user_id,
            order_id=None,
            query=query,
            customer_answer=customer_answer,
            agent_draft_en=draft,
        )
        return WorkflowResult(
            intent=Intent.ORDER_REFUND_HANDOFF,
            answer_key="ai.intent.orderRefundHandoff",
            answer_text=customer_answer,
        )

    event_note = (
        _load_latest_order_event_note(client, snapshot.order_id) if snapshot else None
    )
    customer_answer = (
        "Thanks — I've sent your refund request to our support team for a human review. "
        "They'll reply to you; I can't approve or process refunds in this chat."
    )
    draft = _build_agent_draft_en(query=query, snapshot=snapshot, event_note=event_note)
    _insert_handoff(
        client,
        customer_id=user_id,
        order_id=snapshot.order_id if snapshot else None,
        query=query,
        customer_answer=customer_answer,
        agent_draft_en=draft,
    )
    orders: list[OrderRef] = []
    if snapshot:
        orders.append(
            OrderRef(
                id=snapshot.order_id,
                ref=snapshot.ref,
                status=snapshot.status,
                status_key=snapshot.status_key,
                fulfilment=snapshot.fulfilment,
                created_at=snapshot.created_at,
            )
        )
    return WorkflowResult(
        intent=Intent.ORDER_REFUND_HANDOFF,
        answer_key="ai.intent.orderRefundHandoff",
        answer_text=customer_answer,
        orders=orders,
    )


async def maybe_run_order_triage(
    client: Any, *, query: str, user_id: str | None
) -> WorkflowResult | None:
    """Enhanced order triage when ``ask_order_triage`` is ON; otherwise defer to legacy workflow."""
    if not order_triage_enabled(client):
        return None
    kind = classify_triage(query)
    if kind is TriageKind.NONE:
        return None
    if kind is TriageKind.REFUND_HANDOFF:
        return _refund_handoff_workflow(client, user_id=user_id, query=query)
    return _status_workflow(client, user_id=user_id, query=query)


__all__ = [
    "FLAG",
    "TriageKind",
    "classify_triage",
    "maybe_run_order_triage",
    "order_triage_enabled",
]