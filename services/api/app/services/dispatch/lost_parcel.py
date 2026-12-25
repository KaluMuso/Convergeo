"""Convergeo pays a shop for a parcel lost or damaged after the rider signed for it.

The rule (King, 25 Dec 2026): the item price, once the rider has signed, up to K1,000 an
order during the pilot. ``public.lost_parcel_payment_check`` holds the rule: the preview
reads it, and the payment runs it again under the order lock inside the ledger transaction,
so nothing can be paid on a stale answer. The buyer's refund is a separate path.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from app.errors import AppError
from app.services.ledger.engine import (
    LedgerError,
    ensure_vendor_ledger_accounts,
    post_transaction,
)
from app.services.ledger.templates import LedgerTemplate
from app.services.orders.audit import run_sql_script, sql_literal

ParcelReason = Literal["lost", "damaged"]

_UUID_RE = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)

#: ``problem`` from the database rule -> (http status, message for the admin).
_PROBLEMS: dict[str, tuple[int, str]] = {
    "order_not_found": (404, "Order not found"),
    "switched_off": (409, "Payments for lost or damaged parcels are switched off"),
    "already_paid": (409, "The shop was already paid for this parcel"),
    "shop_already_paid": (409, "The shop was already paid for this order"),
    "order_not_cancelled": (409, "Cancel the order first, then pay the shop"),
    "not_goods": (409, "Only orders for goods can be paid as a lost or damaged parcel"),
    "rider_never_signed": (409, "The rider never signed for this parcel"),
    "parcel_not_lost": (
        409,
        "This parcel is still on its way, was delivered or went back to the shop",
    ),
    "limit_not_set": (409, "The most Convergeo pays for one order isn't set"),
    "nothing_to_pay": (409, "There is nothing to pay on this order"),
    "amount_changed": (409, "The amount changed. Load the order again"),
}


@dataclass(frozen=True, slots=True)
class LostParcelCheck:
    order_id: str
    problem: str | None
    vendor_id: str | None
    dispatch_id: str | None
    item_ngwee: int
    cap_ngwee: int
    pay_ngwee: int
    #: What was recorded when the delivery failed, so the admin sees a refusal at the door.
    failure_code: str | None = None
    failure_reason: str | None = None


@dataclass(frozen=True, slots=True)
class LostParcelPayment:
    order_id: str
    reason: str
    paid_ngwee: int
    item_ngwee: int
    recorded_at: str
    replayed: bool


def _uuid_sql(value: str) -> str:
    if not _UUID_RE.fullmatch(value):
        raise AppError(code="validation_error", message="Invalid id", http_status=422)
    return f"'{value}'::uuid"


def _problem_error(problem: str) -> AppError:
    status, message = _PROBLEMS[problem]
    return AppError(code=f"lost_parcel_{problem}", message=message, http_status=status)


def _unavailable() -> AppError:
    return AppError(
        code="lost_parcel_unavailable",
        message="The payment couldn't be recorded. Nothing was changed",
        http_status=503,
    )


def _json_row(script: str) -> dict[str, Any] | None:
    result = run_sql_script(script)
    if not result.ok:
        raise _unavailable()
    if not result.rows:
        return None
    parsed = json.loads(result.rows[0])
    return parsed if isinstance(parsed, dict) else None


def check_lost_parcel(order_id: str) -> LostParcelCheck:
    """What the rule says about this order now, and what the shop would be paid."""
    row = _json_row(f"SELECT public.lost_parcel_payment_check({_uuid_sql(order_id)})::text;")
    if row is None:
        raise _unavailable()
    if row.get("problem") == "order_not_found":
        raise _problem_error("order_not_found")
    return LostParcelCheck(
        order_id=order_id,
        problem=row.get("problem"),
        vendor_id=row.get("vendor_id"),
        dispatch_id=row.get("dispatch_id"),
        item_ngwee=int(row.get("item_ngwee") or 0),
        cap_ngwee=int(row.get("cap_ngwee") or 0),
        pay_ngwee=int(row.get("pay_ngwee") or 0),
        failure_code=row.get("failure_code"),
        failure_reason=row.get("failure_reason"),
    )


def _recorded(order_id: str) -> dict[str, Any] | None:
    return _json_row(
        "SELECT row_to_json(p)::text FROM public.lost_parcel_payments p "
        f"WHERE p.order_id = {_uuid_sql(order_id)};"
    )


def _replay_or_refuse(
    order_id: str, *, reason: str, amount_ngwee: int, note: str, admin_user_id: str
) -> LostParcelPayment:
    """The same admin sending the same payment again gets the first result; nobody pays twice."""
    row = _recorded(order_id)
    if (
        row is None
        or str(row.get("reason")) != reason
        or int(row.get("paid_ngwee") or 0) != amount_ngwee
        or str(row.get("note")) != note
        or str(row.get("recorded_by")) != admin_user_id
    ):
        raise _problem_error("already_paid")
    return LostParcelPayment(
        order_id=order_id,
        reason=reason,
        paid_ngwee=amount_ngwee,
        item_ngwee=int(row.get("item_ngwee") or 0),
        recorded_at=str(row.get("recorded_at") or ""),
        replayed=True,
    )


def _refuse_own_shop(vendor_id: str, admin_user_id: str) -> None:
    """Nobody pays their own shop (the rule King set for cash orders); a superadmin may."""
    result = run_sql_script(
        "SELECT (owner_user_id IS NOT DISTINCT FROM "
        f"{_uuid_sql(admin_user_id)})::text FROM public.vendors WHERE id = {_uuid_sql(vendor_id)};"
    )
    if not result.ok or not result.rows:
        raise _unavailable()
    if result.rows[0] in {"t", "true"}:
        raise AppError(
            code="lost_parcel_own_shop",
            message="Another admin must pay for a parcel from your own shop",
            http_status=403,
        )


def _guard_sql(*, order_id: str, amount_ngwee: int) -> str:
    """Lock the order the way ``transition_order`` does (row, then escrow lock), then run
    the rule again. Any problem aborts the whole transaction."""
    order_sql = _uuid_sql(order_id)
    tag = f"lp_{uuid.uuid4().hex}"
    return f"""
DO ${tag}$
DECLARE v jsonb;
BEGIN
  PERFORM 1 FROM public.orders WHERE id = {order_sql} FOR UPDATE;
  PERFORM pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
  v := public.lost_parcel_payment_check({order_sql});
  IF v ->> 'problem' IS NOT NULL THEN
    RAISE EXCEPTION 'LOST_PARCEL:%:', v ->> 'problem';
  END IF;
  IF (v ->> 'pay_ngwee')::bigint IS DISTINCT FROM {int(amount_ngwee)} THEN
    RAISE EXCEPTION 'LOST_PARCEL:amount_changed:';
  END IF;
END
${tag}$;
"""


def _record_sql(
    *, order_id: str, reason: str, note: str, admin_user_id: str, request_id: str | None
) -> str:
    """The payment row and its audit row, in the ledger transaction."""
    order_sql = _uuid_sql(order_id)
    actor_sql = _uuid_sql(admin_user_id)
    request_sql = sql_literal(request_id[:128]) if request_id else "NULL"
    return f"""
INSERT INTO public.lost_parcel_payments
  (order_id, dispatch_id, vendor_id, reason, item_ngwee, cap_ngwee, paid_ngwee, note, recorded_by)
SELECT {order_sql}, (c.v ->> 'dispatch_id')::uuid, (c.v ->> 'vendor_id')::uuid,
       {sql_literal(reason)}, (c.v ->> 'item_ngwee')::bigint, (c.v ->> 'cap_ngwee')::bigint,
       (c.v ->> 'pay_ngwee')::bigint, {sql_literal(note)}, {actor_sql}
FROM (SELECT public.lost_parcel_payment_check({order_sql}) AS v) c;
INSERT INTO public.audit_log (actor, action, entity_type, entity_id, after, reason, request_id)
SELECT {actor_sql}, 'order.lost_parcel_paid', 'order', p.order_id,
       jsonb_build_object('reason', p.reason, 'item_ngwee', p.item_ngwee,
                          'cap_ngwee', p.cap_ngwee, 'paid_ngwee', p.paid_ngwee,
                          'dispatch_id', p.dispatch_id, 'vendor_id', p.vendor_id),
       {sql_literal(note)}, {request_sql}
FROM public.lost_parcel_payments p WHERE p.order_id = {order_sql};
"""


def pay_lost_parcel(
    *,
    order_id: str,
    reason: ParcelReason,
    amount_ngwee: int,
    note: str,
    admin_user_id: str,
    superadmin: bool = False,
    request_id: str | None = None,
) -> LostParcelPayment:
    """Credit the shop. The ledger entry, the payment row and the audit row commit together."""
    text = note.strip()
    if not 10 <= len(text) <= 500:
        raise AppError(
            code="validation_error",
            message="Say what happened in 10 to 500 characters",
            http_status=422,
        )

    def replay() -> LostParcelPayment:
        return _replay_or_refuse(
            order_id,
            reason=reason,
            amount_ngwee=amount_ngwee,
            note=text,
            admin_user_id=admin_user_id,
        )

    check = check_lost_parcel(order_id)
    if check.problem == "already_paid":
        return replay()
    if check.problem is not None:
        raise _problem_error(check.problem)
    if amount_ngwee != check.pay_ngwee:
        raise _problem_error("amount_changed")

    vendor_id = str(check.vendor_id)
    if not superadmin:
        _refuse_own_shop(vendor_id, admin_user_id)
    try:
        ensure_vendor_ledger_accounts(vendor_id)
        posted = post_transaction(
            idempotency_key=f"lost-parcel-{order_id}",
            template=LedgerTemplate.LOST_PARCEL_PAYMENT,
            order_id=order_id,
            precondition_sql=_guard_sql(order_id=order_id, amount_ngwee=amount_ngwee),
            followup_sql=_record_sql(
                order_id=order_id,
                reason=reason,
                note=text,
                admin_user_id=admin_user_id,
                request_id=request_id,
            ),
            amount_ngwee=amount_ngwee,
            vendor_id=vendor_id,
        )
    except LedgerError as exc:
        found = re.search(r"LOST_PARCEL:([a-z_]+):", str(exc))
        problem = found.group(1) if found else None
        if problem == "already_paid":
            return replay()
        if problem in _PROBLEMS:
            raise _problem_error(problem) from exc
        raise _unavailable() from exc
    if not posted.created:
        return replay()
    row = _recorded(order_id)
    return LostParcelPayment(
        order_id=order_id,
        reason=reason,
        paid_ngwee=amount_ngwee,
        item_ngwee=check.item_ngwee,
        recorded_at=str((row or {}).get("recorded_at") or ""),
        replayed=False,
    )
