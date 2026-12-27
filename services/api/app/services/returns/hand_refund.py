"""Hand refunds for returns on cash (pay at the door) orders.

The vendor's accept parks the return in ``awaiting_hand_refund`` (see
``lane1._accept_cod_return_for_hand_refund``). The business then refunds the buyer by
Mobile Money by hand, and an admin records it here: amount, reference, who, when.
Nothing in this module moves money, posts a ledger leg or calls Lenco.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast

from app.errors import AppError
from app.services.escrow.release_accounting import delivery_funding_idempotency_key
from app.services.ledger.engine import (
    LedgerError,
    _fetch_transaction_by_idempotency_key,
    ensure_vendor_ledger_accounts,
    post_transaction,
)
from app.services.ledger.templates import LedgerTemplate
from app.services.orders.audit import order_row_share_lock_sql, run_sql_script, sql_literal
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES
from app.services.refunds.execute import _cod_cash_collected, _order_is_cod
from app.services.returns import hand_refund_policy as policy
from app.services.returns.lane1 import (
    HAND_REFUND_PENDING_STATUS,
    ServiceRoleClient,
    _item_ngwee,
    _load_order_row,
    _load_return_row,
    _rows,
    shop_funded_delivery_ngwee,
)

MAX_REFERENCE_LEN = 120
_MSISDN_RE = re.compile(r"^\+260[0-9]{9}$")


def _refund_cap_ngwee(return_row: dict[str, Any]) -> int:
    breakdown = return_row.get("fee_breakdown")
    total = breakdown.get("total_ngwee") if isinstance(breakdown, dict) else None
    return total if isinstance(total, int) and not isinstance(total, bool) else 0


def list_awaiting_hand_refunds(service_client: ServiceRoleClient) -> list[dict[str, Any]]:
    """Returns the vendor accepted on cash orders that still need a hand refund."""
    response = (
        service_client.client.table("returns")
        .select("*")
        .eq("status", HAND_REFUND_PENDING_STATUS)
        .execute()
    )
    out: list[dict[str, Any]] = []
    for ret in _rows(response):
        item_rows = _rows(
            service_client.client.table("order_items")
            .select("id, order_id, qty, title_snapshot")
            .eq("id", str(ret["order_item_id"]))
            .execute()
        )
        if not item_rows:
            continue
        item = item_rows[0]
        order = _load_order_row(service_client, str(item["order_id"]))
        out.append(
            {
                "id": str(ret["id"]),
                "order_id": str(item["order_id"]),
                "customer_id": str(order.get("customer_id") or ""),
                "item_title": item.get("title_snapshot") or "Item",
                "item_qty": item.get("qty", 1),
                "refund_ngwee": _refund_cap_ngwee(ret),
                "created_at": ret.get("created_at"),
                "updated_at": ret.get("updated_at"),
            }
        )
    out.sort(key=lambda row: str(row.get("updated_at") or ""))
    return out


def list_failed_refund_returns(service_client: ServiceRoleClient) -> list[dict[str, Any]]:
    """Open paid-order returns whose automatic refund failed and has nothing live behind it.

    Each one holds the shop's earnings until an admin closes it (``cancel_hand_refund``).
    """
    failed = _rows(
        service_client.client.table("refunds")
        .select("order_id, source_key, status, breakdown")
        .eq("status", "failed")
        .execute()
    )
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for refund in failed:
        match = re.fullmatch(
            r"return-([0-9a-fA-F-]{36})(?:-refund)?", str(refund.get("source_key") or "")
        )
        breakdown = refund.get("breakdown")
        ambiguous = (
            isinstance(breakdown, dict)
            and breakdown.get("ledger_reversal") == "manual_review_ambiguous_failure"
        )
        # An ambiguous failure may have moved money: finance settles it, never this list.
        if match is None or match.group(1) in seen or ambiguous:
            continue
        return_id = match.group(1)
        seen.add(return_id)
        rows = _rows(
            service_client.client.table("returns").select("*").eq("id", return_id).execute()
        )
        if not rows or str(rows[0].get("status")) not in ("requested", "approved"):
            continue
        live = [
            r
            for r in _rows(
                service_client.client.table("refunds")
                .select("source_key, status")
                .eq("order_id", str(refund["order_id"]))
                .execute()
            )
            if str(r.get("source_key") or "").startswith(f"return-{return_id}")
            and str(r.get("status")) in ACTIVE_REFUND_STATUSES
        ]
        if live:
            continue
        ret = rows[0]
        items = _rows(
            service_client.client.table("order_items")
            .select("id, order_id, qty, title_snapshot")
            .eq("id", str(ret["order_item_id"]))
            .execute()
        )
        if not items:
            continue
        order = _load_order_row(service_client, str(items[0]["order_id"]))
        out.append(
            {
                "id": return_id,
                "order_id": str(items[0]["order_id"]),
                "customer_id": str(order.get("customer_id") or ""),
                "item_title": items[0].get("title_snapshot") or "Item",
                "item_qty": items[0].get("qty", 1),
                "refund_ngwee": _refund_cap_ngwee(ret),
                "created_at": ret.get("created_at"),
                "updated_at": ret.get("updated_at"),
            }
        )
    out.sort(key=lambda row: str(row.get("updated_at") or ""))
    return out


def _item_commission_ngwee(
    snapshot: dict[str, Any], *, listing_id: str | None, item_ngwee: int
) -> int:
    """Commission charged at purchase time on this item's own snapshot line.

    The order's purchase-time snapshot holds one line per listing with its own rate, so the
    item's commission is that line's commission, never a share of the order total. If the
    item cannot be matched to exactly one commission (no matching line, or matching lines
    that disagree) the refund is refused rather than guessed.
    """
    from app.services.commissions.engine import compute_order_commission

    lines = compute_order_commission(snapshot).lines
    matches = [
        line
        for line in lines
        if line.line_total_ngwee == item_ngwee
        and (listing_id is None or line.listing_id is None or line.listing_id == listing_id)
    ]
    commissions = {line.commission_ngwee for line in matches}
    if len(commissions) != 1:
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="The returned item does not match one purchase-time commission line",
            http_status=409,
        )
    commission = commissions.pop()
    if commission < 0 or commission > item_ngwee:
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="The item's commission does not fit its price",
            http_status=409,
        )
    return commission


def _item_listing_id(service_client: ServiceRoleClient, item_id: str) -> str | None:
    rows = _rows(
        service_client.client.table("order_item_products")
        .select("listing_id")
        .eq("order_item_id", item_id)
        .execute()
    )
    return str(rows[0]["listing_id"]) if rows and rows[0].get("listing_id") else None


def _paid_item_ngwee(service_client: ServiceRoleClient, *, order_id: str, item_ngwee: int) -> int:
    """The item price less its coupon share: what the buyer actually paid for it.

    Pilot coupons are shop-funded. A platform-funded coupon would split differently (the
    platform, not the shop, carries the discount), so it is refused rather than guessed.
    """
    from app.services.refunds.execute import ServiceRoleClient as RefundClient
    from app.services.refunds.execute import _coupon_share

    rows = _rows(
        service_client.client.table("orders")
        .select("coupon_discount_ngwee, coupon_funder")
        .eq("id", order_id)
        .limit(1)
        .execute()
    )
    order = rows[0] if rows else {}
    share = _coupon_share(
        cast("RefundClient", service_client),
        order=order,
        order_id=order_id,
        refunded_items_ngwee=item_ngwee,
    )
    if share.discount_ngwee <= 0:
        return item_ngwee
    if share.funder == "platform":
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="A platform-funded coupon cannot be split by hand yet",
            http_status=409,
        )
    return max(0, item_ngwee - share.discount_ngwee)


@dataclass(frozen=True, slots=True)
class _Split:
    order_id: str
    vendor_id: str
    vendor_net: int
    commission: int
    delivery: int
    collectable: int


def _split_refund(service_client: ServiceRoleClient, *, return_row: dict[str, Any]) -> _Split:
    """Split the returned item's money from the order's purchase-time commission snapshot.

    The shop's net is the item price minus the commission charged on that item's own
    line at purchase; Convergeo's commission and any paid delivery come back to the buyer.
    """
    from app.services.payments.cod import _load_cod_order

    items = _rows(
        service_client.client.table("order_items")
        .select("*")
        .eq("id", str(return_row["order_item_id"]))
        .execute()
    )
    if not items:
        raise AppError(code="not_found", message="Order item not found", http_status=404)
    item_ngwee = _item_ngwee(items[0])
    order_id = str(items[0]["order_id"])
    ctx = _load_cod_order(order_id)
    if ctx.items_ngwee <= 0 or item_ngwee <= 0 or item_ngwee > ctx.items_ngwee:
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="The returned item does not fit the order total",
            http_status=409,
        )
    # A coupon reduced what the buyer paid for the item and, when the shop funded it, the line
    # the purchase-time commission was taken on. The refund (and the parked amount) is the
    # item less its coupon share, so the split works from that same figure.
    paid_item_ngwee = _paid_item_ngwee(service_client, order_id=order_id, item_ngwee=item_ngwee)
    commission = _item_commission_ngwee(
        ctx.commission_snapshot,
        listing_id=_item_listing_id(service_client, str(items[0]["id"])),
        item_ngwee=paid_item_ngwee,
    )
    breakdown = return_row.get("fee_breakdown")
    delivery = breakdown.get("delivery_ngwee") if isinstance(breakdown, dict) else 0
    delivery = delivery if isinstance(delivery, int) and delivery > 0 else 0
    return _Split(
        order_id=order_id,
        vendor_id=ctx.vendor_id,
        vendor_net=paid_item_ngwee - commission,
        commission=commission,
        delivery=delivery,
        collectable=ctx.collectable_ngwee,
    )


@dataclass(frozen=True, slots=True)
class HandRefundRecord:
    """What was recorded, for the API response. ``replayed`` is an identical repeat."""

    return_id: str
    status: str
    amount_ngwee: int
    reference: str
    refunded_on: str
    momo_number: str
    recorded_by: str
    recorded_at: str
    ledger_transaction_id: str | None
    replayed: bool


_SQL_ERRORS: dict[str, tuple[str, str, int]] = {
    # The unique index on the reference: one transfer pays one return.
    "return_hand_refunds_one_transfer_uidx": (
        "hand_refund_reference_used",
        "This Mobile Money reference is already recorded for another return. If one transfer "
        "paid for both, do not send the money again: ask finance to settle it",
        409,
    ),
    "return_not_awaiting_hand_refund": (
        "return_not_awaiting_hand_refund",
        "This return is not waiting for a hand refund",
        409,
    ),
    "cod_not_collected": (
        "cod_not_collected",
        "The cash for this order has not been confirmed as collected yet",
        409,
    ),
    "hand_refund_exceeds_collected": (
        "hand_refund_exceeds_collected",
        "Refunds on this order would be more than the cash collected",
        409,
    ),
    "hand_refund_return_changed": (
        "hand_refund_return_changed",
        "This return changed while you were recording the refund. Reload and try again",
        409,
    ),
    "return_transition_conflict": (
        "return_transition_conflict",
        "Concurrent transition changed return state",
        409,
    ),
}


_MAX_REFUND_AGE_DAYS = 365
_CANCELLABLE_STATUSES = frozenset({HAND_REFUND_PENDING_STATUS, "requested", "approved"})


def _quote_tag() -> str:
    """An unguessable dollar-quote tag, so no reference or reason can close the block."""
    return f"hr_{uuid.uuid4().hex}"


def _uuid_sql(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", value):
        raise AppError(code="validation_error", message="Invalid id", http_status=422)
    return f"'{value}'::uuid"


def _load_recorded(return_id: str) -> dict[str, Any] | None:
    """The recorded hand refund for a return (admin-only table), or ``None``."""
    result = run_sql_script(
        "SELECT row_to_json(h)::text FROM public.return_hand_refunds h "
        f"WHERE h.return_id = {_uuid_sql(return_id)};"
    )
    if not result.ok:
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not read the recorded refund; nothing was changed",
            http_status=503,
        )
    if not result.rows:
        return None
    parsed = json.loads(result.rows[0])
    return parsed if isinstance(parsed, dict) else None


def _matches_request(
    recorded: dict[str, Any],
    *,
    amount_ngwee: int,
    reference: str,
    refunded_on: date,
    momo_number: str,
    admin_user_id: str,
) -> bool:
    return (
        int(recorded.get("amount_ngwee") or 0) == amount_ngwee
        and str(recorded.get("reference")) == reference
        and str(recorded.get("refunded_on")) == refunded_on.isoformat()
        and str(recorded.get("msisdn")) == momo_number
        and str(recorded.get("recorded_by")) == admin_user_id
    )


def _replay_or_conflict(
    return_id: str,
    *,
    amount_ngwee: int,
    reference: str,
    refunded_on: date,
    momo_number: str,
    admin_user_id: str,
) -> HandRefundRecord:
    """An identical repeat succeeds without posting again; a different one is a conflict."""
    recorded = _load_recorded(return_id)
    if recorded is not None and _matches_request(
        recorded,
        amount_ngwee=amount_ngwee,
        reference=reference,
        refunded_on=refunded_on,
        momo_number=momo_number,
        admin_user_id=admin_user_id,
    ):
        return HandRefundRecord(
            return_id=return_id,
            status="completed",
            amount_ngwee=amount_ngwee,
            reference=reference,
            refunded_on=refunded_on.isoformat(),
            momo_number=momo_number,
            recorded_by=admin_user_id,
            recorded_at=str(recorded.get("recorded_at") or ""),
            ledger_transaction_id=None,
            replayed=True,
        )
    if recorded is None:
        # Nothing was recorded: the return was cancelled or changed under us, not refunded.
        raise AppError(
            code="return_not_awaiting_hand_refund",
            message="This return was cancelled or changed before the refund was recorded",
            http_status=409,
        )
    raise AppError(
        code="hand_refund_conflict",
        message="A different hand refund was already recorded for this return",
        http_status=409,
    )


def _audit_insert_sql(
    *,
    actor_id: str,
    action: str,
    return_id: str,
    before: dict[str, Any],
    after: dict[str, Any],
    reason: str,
    request_id: str | None,
) -> str:
    request_sql = sql_literal(request_id[:128]) if request_id else "NULL"
    return (
        "INSERT INTO public.audit_log "
        "(actor, action, entity_type, entity_id, before, after, reason, request_id) VALUES ("
        f"{_uuid_sql(actor_id)}, {sql_literal(action)}, 'return', {_uuid_sql(return_id)}, "
        f"{sql_literal(json.dumps(before))}::jsonb, {sql_literal(json.dumps(after))}::jsonb, "
        f"{sql_literal(reason[:1000])}, {request_sql});"
    )


def _record_guard_sql(
    *,
    return_id: str,
    order_id: str,
    amount_ngwee: int,
    collected_ngwee: int,
    reference: str,
    refunded_on: date,
    momo_number: str,
    admin_user_id: str,
    delivery_ngwee: int,
    holds_claim: bool = False,
) -> str:
    """Lock the order, re-check everything and claim the return, inside the posting
    transaction. Anything wrong aborts it, so no ledger row or status change survives."""
    order_sql = _uuid_sql(order_id)
    statuses = ", ".join(sql_literal(s) for s in sorted(ACTIVE_REFUND_STATUSES))
    key = sql_literal(f"cod-collect-{order_id}")
    tag = _quote_tag()
    return f"""
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
SELECT pg_advisory_xact_lock(hashtext('vendor_payout_reserve:' ||
  (SELECT vendor_id::text FROM public.orders WHERE id = {order_sql})));
DO ${tag}$
DECLARE
  v_status text;
  v_other bigint;
  v_total bigint;
  v_delivery bigint;
  v_claim uuid;
BEGIN
  SELECT status, delivery_refund_order_id,
         CASE WHEN jsonb_typeof(fee_breakdown -> 'total_ngwee') = 'number'
              THEN (fee_breakdown ->> 'total_ngwee')::bigint ELSE 0 END,
         CASE WHEN jsonb_typeof(fee_breakdown -> 'delivery_ngwee') = 'number'
              THEN (fee_breakdown ->> 'delivery_ngwee')::bigint ELSE 0 END
  INTO v_status, v_claim, v_total, v_delivery
  FROM public.returns WHERE id = {_uuid_sql(return_id)} FOR UPDATE;
  IF v_status IS DISTINCT FROM 'awaiting_hand_refund' THEN
    RAISE EXCEPTION 'return_not_awaiting_hand_refund';
  END IF;
  -- The amount, split and shop credit were worked out before this lock. Cancelling a
  -- sibling return can move the delivery claim onto this one in between: refuse, rather
  -- than commit a refund that no longer matches what the return is owed.
  IF v_total <> {int(amount_ngwee)} OR v_delivery <> {int(delivery_ngwee)}
     OR (v_claim IS NOT NULL) IS DISTINCT FROM {"true" if holds_claim else "false"} THEN
    RAISE EXCEPTION 'hand_refund_return_changed';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.ledger_transactions WHERE idempotency_key = {key}) THEN
    RAISE EXCEPTION 'cod_not_collected';
  END IF;
  SELECT coalesce((SELECT sum(amount_ngwee) FROM public.return_hand_refunds
                   WHERE order_id = {order_sql}), 0)
       + coalesce((SELECT sum(amount_ngwee) FROM public.refunds
                   WHERE order_id = {order_sql} AND status IN ({statuses})), 0)
  INTO v_other;
  IF v_other + {int(amount_ngwee)} > {int(collected_ngwee)} THEN
    RAISE EXCEPTION 'hand_refund_exceeds_collected';
  END IF;
  INSERT INTO public.return_hand_refunds
    (return_id, order_id, amount_ngwee, reference, msisdn, refunded_on, recorded_by)
  VALUES ({_uuid_sql(return_id)}, {order_sql}, {int(amount_ngwee)}, {sql_literal(reference)},
          {sql_literal(momo_number)}, {sql_literal(refunded_on.isoformat())}::date,
          {_uuid_sql(admin_user_id)});
END
${tag}$;
"""


def record_hand_refund(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    amount_ngwee: int,
    reference: str,
    refunded_on: date,
    momo_number: str,
    admin_user_id: str,
    request_id: str | None = None,
) -> HandRefundRecord:
    """Record the hand refund: ledger posting, return status, record row and audit row
    commit together or not at all.

    An identical repeat (same amount, reference, date, number and admin) succeeds without
    posting again; a different record for the same return is a 409 conflict.
    """
    ref = reference.strip()
    if not ref or len(ref) > MAX_REFERENCE_LEN:
        raise AppError(
            code="validation_error",
            message="A refund reference (1 to 120 characters) is required",
            http_status=422,
        )
    if not re.search(r"[A-Za-z0-9]", ref):
        raise AppError(
            code="validation_error",
            message="The refund reference must contain letters or digits",
            http_status=422,
        )
    if not _MSISDN_RE.match(momo_number):
        raise AppError(
            code="validation_error",
            message="The Mobile Money number must look like +260971234567",
            http_status=422,
        )
    today = datetime.now(UTC).date()
    if refunded_on > today or refunded_on < today - timedelta(days=_MAX_REFUND_AGE_DAYS):
        raise AppError(
            code="validation_error",
            message="The refund date cannot be in the future or more than a year ago",
            http_status=422,
        )

    def _replay() -> HandRefundRecord:
        return _replay_or_conflict(
            return_id,
            amount_ngwee=amount_ngwee,
            reference=ref,
            refunded_on=refunded_on,
            momo_number=momo_number,
            admin_user_id=admin_user_id,
        )

    return_row = _load_return_row(service_client, return_id)
    status = str(return_row.get("status"))
    if status == "completed":
        return _replay()
    if status != HAND_REFUND_PENDING_STATUS:
        raise AppError(
            code="return_not_awaiting_hand_refund",
            message="This return is not waiting for a hand refund",
            http_status=409,
            details={"status": return_row.get("status")},
        )
    cap = _refund_cap_ngwee(return_row)
    if amount_ngwee <= 0 or amount_ngwee > cap:
        raise AppError(
            code="hand_refund_amount_invalid",
            message="The refund amount must be above zero and not more than the return allows",
            http_status=422,
            details={"max_ngwee": cap},
        )
    if amount_ngwee != cap:
        # The ledger entry follows what the return entitles; a part refund would need a
        # different split, so it is refused rather than guessed.
        raise AppError(
            code="hand_refund_amount_mismatch",
            message="Record the full refund amount shown for this return",
            http_status=422,
            details={"expected_ngwee": cap},
        )
    split = _split_refund(service_client, return_row=return_row)
    shop_credit = _shop_delivery_credit(
        service_client, return_row=return_row, order_id=split.order_id
    )
    if split.vendor_net + split.commission + split.delivery != cap:
        raise AppError(
            code="hand_refund_breakdown_mismatch",
            message="The refund does not match the item and delivery amounts",
            http_status=409,
            details={"expected_ngwee": cap},
        )
    if not _cod_cash_collected(split.order_id):
        raise AppError(
            code="cod_not_collected",
            message="The cash for this order has not been confirmed as collected yet",
            http_status=409,
            details={"order_id": split.order_id},
        )
    key = f"return-{return_id}-hand-refund"
    try:
        if _fetch_transaction_by_idempotency_key(key) is not None:
            return _replay()
        ensure_vendor_ledger_accounts(split.vendor_id)
    except LedgerError as exc:
        raise _ledger_unavailable() from exc

    return _commit_hand_refund(
        return_id=return_id,
        split=split,
        shop_credit=shop_credit,
        amount_ngwee=amount_ngwee,
        reference=ref,
        refunded_on=refunded_on,
        momo_number=momo_number,
        admin_user_id=admin_user_id,
        request_id=request_id,
        max_ngwee=cap,
        replay=_replay,
        holds_claim=str(return_row.get("delivery_refund_order_id") or "") == split.order_id,
    )


def _commit_hand_refund(
    *,
    return_id: str,
    split: _Split,
    shop_credit: int,
    amount_ngwee: int,
    reference: str,
    refunded_on: date,
    momo_number: str,
    admin_user_id: str,
    request_id: str | None,
    max_ngwee: int,
    replay: Callable[[], HandRefundRecord],
    holds_claim: bool = False,
) -> HandRefundRecord:
    """The one database transaction: lock, re-check, ledger, record row, status, audit."""
    key = f"return-{return_id}-hand-refund"
    before = {"id": return_id, "status": HAND_REFUND_PENDING_STATUS, "max_ngwee": max_ngwee}
    after = {
        "id": return_id,
        "status": "completed",
        "hand_refund_ngwee": amount_ngwee,
        "hand_refund_reference": reference,
        "hand_refund_date": refunded_on.isoformat(),
        "hand_refund_recorded_by": admin_user_id,
    }
    tag = _quote_tag()
    followup = f"""
DO ${tag}$
BEGIN
  UPDATE public.returns SET status = 'completed'
  WHERE id = {_uuid_sql(return_id)} AND status = 'awaiting_hand_refund';
  IF NOT FOUND THEN
    RAISE EXCEPTION 'return_transition_conflict';
  END IF;
  {
        _audit_insert_sql(
            actor_id=admin_user_id,
            action="admin.returns.hand_refund_recorded",
            return_id=return_id,
            before=before,
            after=after,
            reason=f"Hand refund {reference}",
            request_id=request_id,
        )
    }
END
${tag}$;
"""
    try:
        posted = post_transaction(
            idempotency_key=key,
            template=LedgerTemplate.HAND_REFUND,
            order_id=split.order_id,
            vendor_id=split.vendor_id,
            vendor_net_ngwee=split.vendor_net,
            commission_ngwee=split.commission,
            delivery_ngwee=split.delivery,
            shop_delivery_credit_ngwee=shop_credit,
            precondition_sql=_record_guard_sql(
                return_id=return_id,
                order_id=split.order_id,
                amount_ngwee=amount_ngwee,
                collected_ngwee=split.collectable,
                reference=reference,
                refunded_on=refunded_on,
                momo_number=momo_number,
                admin_user_id=admin_user_id,
                delivery_ngwee=split.delivery,
                holds_claim=holds_claim,
            ),
            followup_sql=followup,
        )
    except LedgerError as exc:
        text = str(exc)
        if "return_not_awaiting_hand_refund" in text or "return_transition_conflict" in text:
            # Another admin finished first: an identical request is a success, not an error.
            return replay()
        for marker, (code, message, http_status) in _SQL_ERRORS.items():
            if marker in text:
                raise AppError(code=code, message=message, http_status=http_status) from exc
        raise _ledger_unavailable() from exc
    if not posted.created:
        # The posting already existed: an earlier request did everything, so this is a repeat.
        return replay()
    recorded = _load_recorded(return_id) or {}
    return HandRefundRecord(
        return_id=return_id,
        status="completed",
        amount_ngwee=amount_ngwee,
        reference=reference,
        refunded_on=refunded_on.isoformat(),
        momo_number=momo_number,
        recorded_by=admin_user_id,
        recorded_at=str(recorded.get("recorded_at") or ""),
        ledger_transaction_id=posted.id,
        replayed=False,
    )


def _ledger_unavailable() -> AppError:
    return AppError(
        code="ledger_account_unavailable",
        message="Could not post the refund to the ledger; nothing was recorded",
        http_status=503,
    )


def _shop_delivery_credit(
    service_client: ServiceRoleClient, *, return_row: dict[str, Any], order_id: str
) -> int:
    """Delivery charge given back to the shop on a shop-fault return (pilot rule).

    Only a shop-fault (lane 1) return that holds the order's delivery claim gets it, so it
    happens once per order; change of mind never does. The rule lives in
    ``hand_refund_policy``.
    """
    if not policy.SHOP_FAULT_REVERSES_SHOP_FUNDED_DELIVERY:
        return 0
    if int(return_row.get("lane") or 0) != 1:
        return 0
    if str(return_row.get("delivery_refund_order_id") or "") != order_id:
        return 0
    funded = shop_funded_delivery_ngwee(_load_order_row(service_client, order_id))
    if funded <= 0:
        return 0
    # Give back only a charge that was really booked: collection and the shop's delivery
    # charge post in separate steps, so a crash between them must not create a credit.
    try:
        charged = _fetch_transaction_by_idempotency_key(delivery_funding_idempotency_key(order_id))
    except Exception as exc:  # noqa: BLE001 - lookup failure must fail closed
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not check the shop's delivery charge; nothing was recorded",
            http_status=503,
        ) from exc
    return funded if charged else 0


def cancel_hand_refund(
    service_client: ServiceRoleClient,
    *,
    return_id: str,
    reason: str,
    admin_user_id: str,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Admin cancels a return waiting for a hand refund (e.g. the item never came back).

    Also the recovery for a paid-order return whose automatic refund failed for good: it
    is closed here (with a reason, audited) so its earnings freeze ends.

    One transaction: take the order lock, require the return is still
    ``awaiting_hand_refund`` with no recorded refund, set it ``rejected``, hand the order's
    delivery claim (and the delivery fee it carries) to the oldest sibling return that
    still waits, and write the audit row. Nothing moved money before this point, so there
    is nothing to reverse. Returns the audit ``before`` and ``after`` views.
    """
    text = reason.strip()
    if not text or len(text) > 500:
        raise AppError(
            code="validation_error",
            message="A reason (1 to 500 characters) is required",
            http_status=422,
        )
    return_row = _load_return_row(service_client, return_id)
    current = str(return_row.get("status"))
    if current not in _CANCELLABLE_STATUSES:
        raise AppError(
            code="return_not_awaiting_hand_refund",
            message="This return is not waiting for a hand refund",
            http_status=409,
            details={"status": return_row.get("status")},
        )
    items = _rows(
        service_client.client.table("order_items")
        .select("order_id")
        .eq("id", str(return_row["order_item_id"]))
        .execute()
    )
    if not items:
        raise AppError(code="not_found", message="Order item not found", http_status=404)
    require_failed_refund = False
    if current != HAND_REFUND_PENDING_STATUS and not _order_is_cod(
        _load_order_row(service_client, str(items[0]["order_id"]))
    ):
        # On a paid order the automatic refund owns a requested/approved return. The only
        # one an admin may close here is one whose refund failed for good: it would
        # otherwise hold the shop's earnings for ever. The database re-checks this (and
        # that no refund is still live) under the order lock.
        require_failed_refund = True
    return _cancel_in_db(
        require_failed_refund=require_failed_refund,
        prior_status=current,
        return_id=return_id,
        order_id=str(items[0]["order_id"]),
        reason=text,
        admin_user_id=admin_user_id,
        request_id=request_id,
    )


def _cancel_in_db(
    *,
    return_id: str,
    order_id: str,
    reason: str,
    admin_user_id: str,
    request_id: str | None,
    prior_status: str = HAND_REFUND_PENDING_STATUS,
    require_failed_refund: bool = False,
) -> dict[str, Any]:
    text = reason
    order_sql = _uuid_sql(order_id)
    return_sql = _uuid_sql(return_id)
    before = {"id": return_id, "status": prior_status}
    after = {"id": return_id, "status": "rejected", "reason": text}
    tag = _quote_tag()
    cancellable_sql = ", ".join(sql_literal(x) for x in sorted(_CANCELLABLE_STATUSES))
    active_sql = ", ".join(sql_literal(x) for x in sorted(ACTIVE_REFUND_STATUSES))
    script = f"""
BEGIN;
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
SELECT pg_advisory_xact_lock(hashtext('vendor_payout_reserve:' ||
  (SELECT vendor_id::text FROM public.orders WHERE id = {order_sql})));
DO ${tag}$
DECLARE
  v_status text;
  v_claim uuid;
  v_fee jsonb;
  v_delivery bigint;
  v_heir uuid;
BEGIN
  SELECT status, delivery_refund_order_id, fee_breakdown
    INTO v_status, v_claim, v_fee
    FROM public.returns WHERE id = {return_sql} FOR UPDATE;
  -- Also closes a cash return stuck as requested/approved (its refund can never run).
  IF v_status IS NULL OR v_status NOT IN ({cancellable_sql})
     OR ({"true" if require_failed_refund else "false"} AND NOT EXISTS (
           SELECT 1 FROM public.refunds
            WHERE source_key LIKE {sql_literal(f"return-{return_id}%")} AND status = 'failed'
              AND coalesce(breakdown ->> 'ledger_reversal', '')
                    <> 'manual_review_ambiguous_failure'))
     OR EXISTS (SELECT 1 FROM public.return_hand_refunds WHERE return_id = {return_sql})
     OR EXISTS (SELECT 1 FROM public.refunds
                WHERE source_key LIKE {sql_literal(f"return-{return_id}%")}
                  AND status IN ({active_sql})) THEN
    RAISE EXCEPTION 'return_transition_conflict';
  END IF;
  UPDATE public.returns SET status = 'rejected', delivery_refund_order_id = NULL
    WHERE id = {return_sql};
  IF v_claim IS NOT NULL THEN
    v_delivery := CASE WHEN jsonb_typeof(v_fee -> 'delivery_ngwee') = 'number'
                       THEN (v_fee ->> 'delivery_ngwee')::bigint ELSE 0 END;
    SELECT r.id INTO v_heir
      FROM public.returns r
      JOIN public.order_items oi ON oi.id = r.order_item_id
     WHERE oi.order_id = {order_sql} AND r.id <> {return_sql}
       AND r.status = 'awaiting_hand_refund' AND r.lane = 1
       AND r.delivery_refund_order_id IS NULL
     ORDER BY r.created_at, r.id LIMIT 1 FOR UPDATE OF r;
    IF v_heir IS NOT NULL THEN
      UPDATE public.returns r SET
        delivery_refund_order_id = {order_sql},
        fee_breakdown = CASE WHEN v_delivery > 0 THEN
          jsonb_set(
            jsonb_set(coalesce(r.fee_breakdown, '{{}}'::jsonb), '{{delivery_ngwee}}',
              to_jsonb(coalesce((r.fee_breakdown ->> 'delivery_ngwee')::bigint, 0) + v_delivery)),
            '{{total_ngwee}}',
            to_jsonb(coalesce((r.fee_breakdown ->> 'total_ngwee')::bigint, 0) + v_delivery))
          ELSE r.fee_breakdown END
       WHERE r.id = v_heir;
    END IF;
  END IF;
  {
        _audit_insert_sql(
            actor_id=admin_user_id,
            action=(
                "admin.returns.failed_refund_closed"
                if require_failed_refund
                else "admin.returns.hand_refund_cancelled"
            ),
            return_id=return_id,
            before=before,
            after=after,
            reason=text,
            request_id=request_id,
        )
    }
END
${tag}$;
COMMIT;
"""
    result = run_sql_script(script)
    if not result.ok:
        if "return_transition_conflict" in (result.error or ""):
            raise AppError(
                code="return_transition_conflict",
                message="This refund is being recorded or was changed; it cannot be cancelled now",
                http_status=409,
            )
        raise AppError(
            code="ledger_account_unavailable",
            message="Could not cancel the hand refund; nothing was changed",
            http_status=503,
        )
    return {"before": before, "after": after}
