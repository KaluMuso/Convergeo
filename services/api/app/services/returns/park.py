"""Park a cash-order return for a hand refund, deciding the delivery claim under the order lock.

The order's delivery fee is refunded once. A return holds that right through
``returns.delivery_refund_order_id`` (a unique index). Three writers touch it: this accept,
the admin cancel that hands a released claim to the next waiting return, and the record that
posts the money. Deciding the claim in Python and letting the index arbitrate meant an
accept could race a cancel's re-assignment and either lose silently or fail the cancel. Here
the whole decision runs in one transaction behind the same locks the other two take
(orders row, then ``order_escrow``), so the outcome never depends on timing.
"""

from __future__ import annotations

import re
import uuid

from app.errors import AppError
from app.services.orders.audit import order_row_share_lock_sql, run_sql_script
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES

HAND_REFUND_PENDING_STATUS = "awaiting_hand_refund"


def _uuid_sql(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", value):
        raise AppError(code="validation_error", message="Invalid id", http_status=422)
    return f"'{value}'::uuid"


def park_script(*, return_id: str, order_id: str, wants_delivery: bool, item_ngwee: int) -> str:
    """The one-transaction script (exposed so tests can run it beside other sessions)."""
    if isinstance(item_ngwee, bool) or not isinstance(item_ngwee, int) or item_ngwee < 0:
        raise AppError(code="validation_error", message="Invalid item amount", http_status=422)
    order_sql = _uuid_sql(order_id)
    return_sql = _uuid_sql(return_id)
    active_sql = ", ".join(f"'{s}'" for s in sorted(ACTIVE_REFUND_STATUSES))
    own_key = f"return-{return_id}-refund"
    tag = f"pk_{uuid.uuid4().hex}"
    wants = "true" if wants_delivery else "false"
    return f"""
BEGIN;
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DO ${tag}$
DECLARE
  v_status text;
  v_fee jsonb;
  v_wants boolean := {wants};
  v_claims boolean;
BEGIN
  SELECT status, fee_breakdown INTO v_status, v_fee
    FROM public.returns WHERE id = {return_sql} FOR UPDATE;
  IF v_status IS DISTINCT FROM 'requested' THEN
    RAISE EXCEPTION 'return_transition_conflict';
  END IF;
  v_claims := v_wants;
  IF v_claims AND (
       EXISTS (SELECT 1 FROM public.returns r
                 JOIN public.order_items oi ON oi.id = r.order_item_id
                WHERE oi.order_id = {order_sql} AND r.id <> {return_sql}
                  AND r.delivery_refund_order_id IS NOT NULL
                  AND r.status IN ('awaiting_hand_refund', 'completed'))
       OR EXISTS (SELECT 1 FROM public.refunds f
                   WHERE f.order_id = {order_sql}
                     AND f.status IN ({active_sql})
                     AND f.source_key <> '{own_key}'
                     AND CASE WHEN jsonb_typeof(f.breakdown -> 'delivery_fee_ngwee') = 'number'
                              THEN (f.breakdown ->> 'delivery_fee_ngwee')::bigint ELSE 0 END > 0)
     ) THEN
    v_claims := false;
  END IF;
  UPDATE public.returns SET
    status = '{HAND_REFUND_PENDING_STATUS}',
    delivery_refund_order_id = CASE WHEN v_claims THEN {order_sql} ELSE NULL END,
    fee_breakdown = CASE
      WHEN v_wants AND NOT v_claims AND jsonb_typeof(v_fee) = 'object' THEN
        jsonb_set(jsonb_set(v_fee, '{{delivery_ngwee}}', '0'::jsonb),
                  '{{total_ngwee}}', to_jsonb({item_ngwee}::bigint))
      ELSE fee_breakdown END
   WHERE id = {return_sql};
END
${tag}$;
COMMIT;
"""


def park_return_for_hand_refund(
    *, return_id: str, order_id: str, wants_delivery: bool, item_ngwee: int
) -> None:
    """Move a ``requested`` cash return to ``awaiting_hand_refund`` (409 if it moved)."""
    result = run_sql_script(
        park_script(
            return_id=return_id,
            order_id=order_id,
            wants_delivery=wants_delivery,
            item_ngwee=item_ngwee,
        )
    )
    if result.ok:
        return
    if "return_transition_conflict" in (result.error or ""):
        raise AppError(
            code="return_transition_conflict",
            message="Concurrent transition changed return state",
            http_status=409,
        )
    raise AppError(
        code="return_park_unavailable",
        message="Could not accept this return right now; nothing was changed",
        http_status=503,
    )


def contest_script(*, return_id: str, order_id: str, opener_id: str, dispute_id: str) -> str:
    """Close a ``requested`` return and open its dispute in one transaction."""
    return_sql = _uuid_sql(return_id)
    order_sql = _uuid_sql(order_id)
    tag = f"ct_{uuid.uuid4().hex}"
    return f"""
BEGIN;
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DO ${tag}$
DECLARE
  v_evidence text[];
BEGIN
  UPDATE public.returns SET status = 'rejected'
   WHERE id = {return_sql} AND status = 'requested'
  RETURNING evidence_paths INTO v_evidence;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'return_transition_conflict';
  END IF;
  INSERT INTO public.disputes (id, order_id, opener_user_id, evidence_paths, status)
  VALUES ({_uuid_sql(dispute_id)}, {order_sql}, {_uuid_sql(opener_id)},
          coalesce(v_evidence, '{{}}'::text[]), 'open');
END
${tag}$;
COMMIT;
"""


def contest_return(*, return_id: str, order_id: str, opener_id: str) -> str:
    """Reject a contested return and open its dispute together; returns the dispute id.

    The payout freeze counts open returns and open disputes. Two separate writes would leave
    a moment (or, after a crash, for ever) in which neither held the shop's earnings.
    """
    dispute_id = str(uuid.uuid4())
    result = run_sql_script(
        contest_script(
            return_id=return_id, order_id=order_id, opener_id=opener_id, dispute_id=dispute_id
        )
    )
    if result.ok:
        return dispute_id
    if "return_transition_conflict" in (result.error or ""):
        raise AppError(
            code="return_transition_conflict",
            message="Concurrent transition changed return state",
            http_status=409,
        )
    raise AppError(
        code="return_contest_unavailable",
        message="Could not contest this return right now; nothing was changed",
        http_status=503,
    )
