"""Guards and read model for booking the cash of a delivered cash (COD) order.

Three things the cash confirmation must not do on a guess:

* Book rider cash while a pay-at-the-door payment is unresolved. Any door session that
  is not settled, any settlement we do not recognise, or any open door-payment exception
  refuses the booking (409), and a lookup that fails refuses it too (503).
* Release the shop's net while a dispute is open, or race a dispute being opened. The
  release posts under the per-order money lock, and the dispute is checked inside that
  same transaction (``release_guard_sql``). Dispute creation takes the same lock
  (migration 20261217120000), so one of the two always sees the other.
* Hide a half-finished booking. ``booking_state`` says whether every posting a confirmed
  collection should have is there, so the admin can finish it (the same confirm call is
  an idempotent repair).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.errors import AppError
from app.services.escrow.release_accounting import OPEN_DISPUTE_STATUSES
from app.services.orders.audit import order_row_share_lock_sql, run_sql_script, sql_literal

#: How a door payment can legitimately end. Anything else is unknown and refuses the booking.
_RESOLVED_DOOR_SETTLEMENTS = ("cash", "mobile_money")
# An expired Mobile Money prompt is NOT resolved by the clock: Lenco can still report a late
# approval. It holds the booking back until it reaches a terminal provider result (the
# attempt becomes failed/successful through the status query) or an admin settles the door
# session (cash / mobile money) on the dispatch board.
BOOKABLE_ORDER_STATUSES = frozenset({"delivered", "completed"})

COLLECTION_AUDIT_ACTION = "cod.collection_confirmed"


class CodBookingGuardError(AppError):
    """Refusal from the cash-booking guards."""


def _order_sql(order_id: str) -> str:
    from app.services.ledger.engine import _sql_uuid

    return _sql_uuid(order_id, "order_id")


def _json_row(script: str, *, code: str, message: str) -> dict[str, Any]:
    result = run_sql_script(script)
    if not result.ok:
        raise CodBookingGuardError(
            code=code, message=message, http_status=503, details={"reason": result.error}
        )
    for raw in result.rows:
        if raw.lstrip().startswith("{"):
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
    raise CodBookingGuardError(code=code, message=message, http_status=503)


def assert_door_payment_resolved(order_id: str) -> None:
    """Refuse booking cash for an order whose pay-at-the-door payment is not settled.

    Fails closed: a failed lookup is a 503, never "no door payment".
    """
    settlements = ", ".join(sql_literal(s) for s in _RESOLVED_DOOR_SETTLEMENTS)
    order_sql = _order_sql(order_id)
    row = _json_row(
        f"""
WITH relevant AS (
  -- A session on a failed or cancelled dispatch that never saw a payment attempt is a
  -- dead end (the rider never reached the door): it must not block a later redelivery.
  SELECT s.* FROM public.door_payment_sessions s
  JOIN public.dispatch_requests d ON d.id = s.dispatch_request_id
  WHERE s.order_id = {order_sql}
    AND NOT (
      d.status IN ('failed', 'cancelled')
      AND NOT EXISTS (
        SELECT 1 FROM public.door_payment_attempts a
        WHERE a.dispatch_request_id = s.dispatch_request_id
          AND a.status IN ('initiated', 'pushed', 'successful', 'expired'))
    )
)
SELECT json_build_object(
  'unsettled', (SELECT count(*) FROM relevant WHERE settled_via IS NULL),
  'unknown', (SELECT count(*) FROM relevant
    WHERE settled_via IS NOT NULL AND settled_via NOT IN ({settlements})),
  'open_exceptions', (
    SELECT count(*) FROM public.door_payment_exceptions e
    WHERE e.order_id = {order_sql} AND e.status IS DISTINCT FROM 'resolved'),
  -- initiated/pushed are in flight. An expired attempt can still turn successful at Lenco,
  -- so it counts while its session is unsettled; once the session is settled it is moot (a
  -- late success then shows up as a successful attempt on a settled session, below). A
  -- successful attempt on a session settled as cash means money was taken twice, until
  -- its exception is resolved.
  'live_attempts', (
    SELECT count(*) FROM public.door_payment_attempts a
    JOIN public.door_payment_sessions x ON x.dispatch_request_id = a.dispatch_request_id
    WHERE a.order_id = {order_sql}
      AND (a.status IN ('initiated', 'pushed')
           OR (a.status = 'expired' AND x.settled_via IS NULL)
           OR (a.status = 'successful' AND x.settled_via = 'cash'
               AND NOT EXISTS (
                 SELECT 1 FROM public.door_payment_exceptions e
                 WHERE e.attempt_id = a.id AND e.status = 'resolved'))))
)::text;
""",
        code="door_payment_lookup_failed",
        message="Could not check the door payment, so cash was not booked",
    )
    unsettled = int(row.get("unsettled") or 0)
    unknown = int(row.get("unknown") or 0)
    exceptions = int(row.get("open_exceptions") or 0)
    live = int(row.get("live_attempts") or 0)
    if unsettled or unknown or exceptions or live:
        raise CodBookingGuardError(
            code="door_payment_unresolved",
            message=(
                "A door payment on this order is not settled. "
                "Resolve it on the dispatch board before booking cash"
            ),
            http_status=409,
            details={
                "unsettled_sessions": unsettled,
                "unrecognised_settlements": unknown,
                "open_exceptions": exceptions,
                "live_attempts": live,
            },
        )


def release_guard_sql(order_id: str, net_ngwee: int) -> str:
    """``precondition_sql`` for the vendor release: order lock, then re-check disputes.

    Taking ``order_escrow`` is what serialises this with dispute creation (a trigger on
    ``disputes`` takes the same lock), so a dispute can never open between the check and
    the release. It also refuses a second release for the order (a manual or dispute
    release under another key already paid the shop) and one larger than the escrow still
    held (a partial refund drained some), so "finish the booking" can never pay the shop
    twice or more than the customer's cash covers.
    """
    from app.services.escrow.release_accounting import manual_release_guard_sql

    order_sql = _order_sql(order_id)
    statuses = ", ".join(sql_literal(s) for s in sorted(OPEN_DISPUTE_STATUSES))
    # Row lock first, advisory lock second: the same order as transition_order (orders
    # FOR UPDATE, then order_escrow) and the disputes trigger, so none of them can deadlock.
    return f"""
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DO $release_dispute_guard$
BEGIN
  IF EXISTS (
    SELECT 1 FROM public.disputes
    WHERE order_id = {order_sql} AND status IN ({statuses})
  ) THEN
    RAISE EXCEPTION 'release_held_open_dispute';
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.ledger_transactions
    WHERE order_id = {order_sql} AND kind = 'release_to_vendor'
      AND idempotency_key IS DISTINCT FROM {sql_literal(f"cod-release-{order_id}")}
  ) THEN
    RAISE EXCEPTION 'release_already_posted';
  END IF;
END
$release_dispute_guard$;
{manual_release_guard_sql(order_id, net_ngwee, replay_key=f"cod-release-{order_id}")}
"""


def collection_guard_sql(order_id: str) -> str:
    """``precondition_sql`` for the cash collection posting itself.

    Same lock order as the release guard (orders row, then ``order_escrow``). The open
    dispute check runs in the posting transaction, so a dispute opened after the router's
    early check cannot be missed. A retry of an already posted collection posts nothing and
    is not judged.
    """
    order_sql = _order_sql(order_id)
    statuses = ", ".join(sql_literal(s) for s in sorted(OPEN_DISPUTE_STATUSES))
    return f"""
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DO $collection_dispute_guard$
BEGIN
  IF EXISTS (SELECT 1 FROM public.ledger_transactions
             WHERE idempotency_key = {sql_literal(f"cod-collect-{order_id}")}) THEN
    RETURN;
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.disputes
    WHERE order_id = {order_sql} AND status IN ({statuses})
  ) THEN
    RAISE EXCEPTION 'release_held_open_dispute';
  END IF;
END
$collection_dispute_guard$;
"""


def revert_release_claim(order_id: str) -> None:
    """Undo this booking's release-gate claim when the release itself was refused.

    The gate is claimed before the release posts. If an open dispute then holds the
    release, a claimed gate with no release behind it would block every later refund
    ("release in progress") forever. Dropping it is safe: a refund or the next release
    re-creates the right gate under the same lock. A release that did post is never undone.
    """
    order_sql = _order_sql(order_id)
    result = run_sql_script(
        f"""
BEGIN;
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DELETE FROM public.order_money_gates g
WHERE g.order_id = {order_sql} AND g.gate = 'release'
  AND NOT EXISTS (
    SELECT 1 FROM public.ledger_transactions
    WHERE order_id = {order_sql} AND kind = 'release_to_vendor');
COMMIT;
"""
    )
    if not result.ok:
        raise CodBookingGuardError(
            code="release_gate_revert_failed",
            message="The held release could not be reset; ask engineering before retrying",
            http_status=503,
            details={"reason": result.error},
        )


def ensure_collection_audit(
    *,
    order_id: str,
    actor_id: str | None,
    before: dict[str, Any],
    after: dict[str, Any],
) -> bool:
    """Write the ``cod.collection_confirmed`` audit row unless one already exists.

    Done under the per-order lock so two concurrent confirms (or a retry after a crash
    between the collection and its audit) write it exactly once. Returns ``True`` when it
    was written now. A failure raises: a booking without its audit is not finished.
    """
    order_sql = _order_sql(order_id)
    actor_sql = f"{sql_literal(actor_id)}::uuid" if actor_id else "NULL"
    action = sql_literal(COLLECTION_AUDIT_ACTION)
    result = run_sql_script(
        f"""
BEGIN;
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
WITH written AS (
  INSERT INTO public.audit_log (actor, action, entity_type, entity_id, before, after)
  SELECT {actor_sql}, {action}, 'order', {order_sql},
         {sql_literal(json.dumps(before))}::jsonb, {sql_literal(json.dumps(after))}::jsonb
  WHERE NOT EXISTS (
    SELECT 1 FROM public.audit_log
    WHERE action = {action} AND entity_type = 'order' AND entity_id = {order_sql})
  RETURNING 1
)
SELECT count(*)::text FROM written;
COMMIT;
"""
    )
    if not result.ok:
        raise CodBookingGuardError(
            code="cod_collection_audit_failed",
            message="The cash booking could not be audited, so it is not finished",
            http_status=503,
            details={"reason": result.error},
        )
    return any(row.strip() == "1" for row in result.rows)


@dataclass(frozen=True, slots=True)
class BookingState:
    """``none`` (cash not booked), ``complete`` or ``incomplete`` (with what is missing)."""

    state: str
    missing: tuple[str, ...] = ()


def booking_state(
    order_id: str,
    *,
    expects_commission: bool,
    expects_delivery_fee: bool,
    expects_release: bool,
    order_status: str,
) -> BookingState:
    """Which postings a confirmed cash collection still lacks.

    ``expects_*`` say what this order's own amounts require (a 0% founding-vendor order
    has no commission posting, a free-delivery order no delivery-fee capture).
    """
    order_sql = _order_sql(order_id)
    row = _json_row(
        f"""
SELECT json_build_object(
  'collected', EXISTS (
    SELECT 1 FROM public.ledger_transactions
    WHERE idempotency_key = {sql_literal(f"cod-collect-{order_id}")}),
  'commission', EXISTS (
    SELECT 1 FROM public.ledger_transactions
    WHERE order_id = {order_sql} AND kind = 'commission_capture'),
  'delivery_fee', EXISTS (
    SELECT 1 FROM public.ledger_transactions
    WHERE order_id = {order_sql} AND kind = 'delivery_fee_capture'),
  'release', EXISTS (
    SELECT 1 FROM public.ledger_transactions
    WHERE order_id = {order_sql} AND kind = 'release_to_vendor'),
  'audit', EXISTS (
    SELECT 1 FROM public.audit_log
    WHERE action = {sql_literal(COLLECTION_AUDIT_ACTION)}
      AND entity_type = 'order' AND entity_id = {order_sql})
)::text;
""",
        code="cod_booking_lookup_failed",
        message="Could not read the cash booking",
    )
    if not row.get("collected"):
        return BookingState("none")
    if order_status not in BOOKABLE_ORDER_STATUSES:
        # Cash booked early (a door-paid order still on its way) is not "unfinished": the
        # remaining postings must wait for delivery, so nothing is offered.
        return BookingState("none")
    missing: list[str] = []
    if expects_commission and not row.get("commission"):
        missing.append("commission")
    if expects_delivery_fee and not row.get("delivery_fee"):
        missing.append("delivery_fee")
    if expects_release and not row.get("release"):
        missing.append("release")
    if not row.get("audit"):
        missing.append("audit")
    return BookingState("incomplete" if missing else "complete", tuple(missing))
