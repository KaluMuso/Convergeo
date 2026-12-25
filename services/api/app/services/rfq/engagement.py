"""RFQ engagement — accept quote → deposit + balance money spine via escrow (M11-P04).

MONEY-CRITICAL. Integer ngwee everywhere; no float on money.

Commission single-capture invariant
------------------------------------
The platform commission is **12% of the TOTAL job value** (deposit + balance),
snapshotted ONCE onto the accepted order's ``commission_snapshot`` at accept time.

There is exactly ONE order per accepted job. The deposit and (later) balance are
two ``order_items`` on that SAME order whose unit prices sum to the total job value.
Because ``compute_order_commission`` derives commission from the single order-level
snapshot (basis = total job value), the merged escrow-release / COD paths capture
commission EXACTLY ONCE for the whole order — it is never captured on the deposit
leg and never re-captured on the balance leg. Adding the balance item later does not
touch the snapshot, so the single-count and the rate are immune to later changes.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from app.errors import AppError
from app.services.commissions.engine import compute_order_commission
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.service_orders import SERVICE_COMMISSION_BASIS
from app.services.payments.gate import payments_enabled
from app.services.rfq.notices import close_other_prices_sql
from app.services.stock.claim import sql_uuid

if TYPE_CHECKING:
    from app.services.offers.service_bookings import ServiceBookingPrice

# Deposit percentage is admin-tunable via platform_config; whole-percent integer.
CONFIG_KEY_DEPOSIT_PCT = "service_deposit_pct"
# Pilot owner decision (C1, 2026-11-07): 100% upfront. No balance checkout exists,
# so an unset config must never create an uncollectable balance.
DEFAULT_SERVICE_DEPOSIT_PCT = 100

# Services commission category (0008 seed: ('services', 1200) = 12%).
SERVICE_COMMISSION_CATEGORY = "services"
DEFAULT_SERVICE_COMMISSION_BPS = 1200

ACCEPTABLE_JOB_STATUSES = frozenset({"open", "quoted"})
QUOTE_EXPIRED_AT_ACCEPT_ERROR = "rfq_quote_expired_at_accept"
QUOTE_PRICE_CHANGED_ERROR = "quote price changed"
PROVIDER_UNAVAILABLE_ERROR = "rfq_provider_unavailable"

# Services are provider-delivered; orders.fulfilment check allows delivery|pickup.
SERVICE_FULFILMENT = "pickup"


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@dataclass(frozen=True, slots=True)
class AcceptResult:
    job_id: str
    quote_id: str
    checkout_group_id: str
    order_id: str
    vendor_id: str
    deposit_order_item_id: str
    total_job_ngwee: int
    deposit_ngwee: int
    balance_ngwee: int
    commission_ngwee: int
    commission_rate_bps: int
    replayed: bool
    #: Bundle discount already inside ``total_job_ngwee`` (0 = no offer).
    offer_discount_ngwee: int = 0


@dataclass(frozen=True, slots=True)
class BalanceItemResult:
    order_id: str
    balance_order_item_id: str | None
    balance_ngwee: int
    created: bool


def provider_unavailable() -> AppError:
    """The shop is suspended or not approved: nobody can start new work with it."""
    return AppError(
        code="conflict",
        message="This provider is not taking bookings right now",
        http_status=409,
        details={"message_key": "services.booking.errors.providerUnavailable"},
    )


def require_online_payment() -> None:
    """A service is paid online only, so don't start one that nobody can pay for."""
    if not payments_enabled():
        raise AppError(
            code="payments_disabled",
            message="Online payment is off right now, so services can't be booked. Try again later",
            http_status=503,
            details={"message_key": "services.booking.errors.paymentsOff"},
        )


def accept_idempotency_key(quote_id: str) -> str:
    """Stable checkout-group idempotency key for accepting one quote."""
    return f"svc-accept-{quote_id}"


def compute_deposit_ngwee(*, total_job_ngwee: int, deposit_pct: int) -> int:
    """Deposit = total * pct%, half-up rounded to integer ngwee (no float)."""
    if total_job_ngwee <= 0:
        msg = "total_job_ngwee must be positive"
        raise ValueError(msg)
    if deposit_pct <= 0 or deposit_pct > 100:
        msg = "deposit_pct must be in 1..100"
        raise ValueError(msg)
    return (total_job_ngwee * deposit_pct + 50) // 100


def build_service_commission_snapshot(
    *,
    total_job_ngwee: int,
    rate_bps: int,
    job_id: str,
    quote_id: str,
) -> dict[str, Any]:
    """Snapshot 12% of the TOTAL job value as a single-line order commission snapshot.

    Basis = total job value (deposit + balance). This is the single source the
    release/COD paths read commission from, guaranteeing one capture for the order.
    """
    return {
        "lines": [
            {
                "listing_id": None,
                "category_key": SERVICE_COMMISSION_CATEGORY,
                "rate_bps": rate_bps,
                "qty": 1,
                "unit_price_ngwee": total_job_ngwee,
                "line_total_ngwee": total_job_ngwee,
                "wholesale": False,
            }
        ],
        "rate_bps": rate_bps,
        "basis": SERVICE_COMMISSION_BASIS,
        "job_id": job_id,
        "quote_id": quote_id,
    }


def _sql_json(value: Mapping[str, Any]) -> str:
    return sql_literal(json.dumps(value, separators=(",", ":"), sort_keys=True))


def _read_config_int(key: str, default: int) -> int:
    key_sql = sql_literal(key)
    script = f"""
SELECT value::text
FROM public.platform_config
WHERE key = {key_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return default
    raw = result.rows[0].strip()
    if raw.isdigit():
        return int(raw)
    if raw.startswith('"') and raw.endswith('"') and raw[1:-1].isdigit():
        return int(raw[1:-1])
    return default


def read_service_deposit_pct() -> int:
    """Configured service deposit percentage (platform_config, default 100)."""
    return _read_config_int(CONFIG_KEY_DEPOSIT_PCT, DEFAULT_SERVICE_DEPOSIT_PCT)


def _read_service_commission_bps() -> int:
    category_sql = sql_literal(SERVICE_COMMISSION_CATEGORY)
    script = f"""
SELECT rate_bps::text
FROM public.commission_rates
WHERE category_key = {category_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows or not result.rows[0].strip().isdigit():
        return DEFAULT_SERVICE_COMMISSION_BPS
    return int(result.rows[0].strip())


def _load_job(job_id: str) -> tuple[str, str] | None:
    """Return (customer_id, status) for a job, or None if missing."""
    job_sql = sql_uuid(job_id, "job_id")
    script = f"""
SELECT customer_id::text || '|' || status
FROM public.jobs
WHERE id = {job_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return None
    parts = result.rows[0].split("|", 1)
    if len(parts) != 2:
        return None
    return parts[0], parts[1]


def _load_quote(quote_id: str) -> tuple[str, str, int, str, str] | None:
    """Return (job_id, provider_vendor_id, amount_ngwee, status, provider_owner_user_id).

    ``provider_owner_user_id`` is the accepted-quote notification recipient (the
    provider being told their quote was accepted); ``''`` when the vendor row or its
    owner is unresolved. Returns ``None`` if the quote is missing.
    """
    quote_sql = sql_uuid(quote_id, "quote_id")
    script = f"""
SELECT q.job_id::text || '|' || q.provider_vendor_id::text
       || '|' || q.amount_ngwee::text || '|' || q.status
       || '|' || COALESCE(v.owner_user_id::text, '')
FROM public.job_quotes q
LEFT JOIN public.vendors v ON v.id = q.provider_vendor_id
WHERE q.id = {quote_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return None
    parts = result.rows[0].split("|", 4)
    if len(parts) != 5 or not parts[2].isdigit():
        return None
    return parts[0], parts[1], int(parts[2]), parts[3], parts[4]


def _parse_snapshot(raw: str) -> dict[str, Any]:
    if not raw.strip():
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _snapshot_total_ngwee(snapshot: Mapping[str, Any]) -> int:
    lines = snapshot.get("lines")
    if not isinstance(lines, list):
        return 0
    total = 0
    for line in lines:
        if isinstance(line, dict):
            total += int(line.get("line_total_ngwee", 0))
    return total


def _load_existing_accept(quote_id: str) -> AcceptResult | None:
    """Idempotent replay: rebuild the AcceptResult from a prior accept, if any."""
    key_sql = sql_literal(accept_idempotency_key(quote_id))
    script = f"""
SELECT
  cg.id::text || '|' || o.id::text || '|' || o.vendor_id::text
  || '|' || oi.id::text || '|' || oi.unit_price_ngwee::text
  || '|' || ois.job_id::text || '|' || oi.offer_discount_ngwee::text
  || '|' || o.commission_snapshot::text
FROM public.checkout_groups cg
JOIN public.orders o ON o.checkout_group_id = cg.id
JOIN public.order_items oi ON oi.order_id = o.id AND oi.item_kind = 'service_deposit'
JOIN public.order_item_services ois ON ois.order_item_id = oi.id
WHERE cg.idempotency_key = {key_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return None
    # commission_snapshot is JSON (may contain '|'); split off the fixed prefix fields only.
    parts = result.rows[0].split("|", 7)
    if len(parts) != 8:
        return None
    (
        checkout_group_id,
        order_id,
        vendor_id,
        item_id,
        deposit_raw,
        job_id,
        discount_raw,
        snapshot_raw,
    ) = parts
    snapshot = _parse_snapshot(snapshot_raw)
    commission = compute_order_commission(snapshot)
    total = _snapshot_total_ngwee(snapshot)
    deposit = int(deposit_raw) if deposit_raw.isdigit() else 0
    return AcceptResult(
        job_id=job_id,
        quote_id=quote_id,
        checkout_group_id=checkout_group_id,
        order_id=order_id,
        vendor_id=vendor_id,
        deposit_order_item_id=item_id,
        total_job_ngwee=total,
        deposit_ngwee=deposit,
        balance_ngwee=total - deposit,
        commission_ngwee=commission.commission_ngwee,
        commission_rate_bps=int(snapshot.get("rate_bps", DEFAULT_SERVICE_COMMISSION_BPS)),
        replayed=True,
        offer_discount_ngwee=int(discount_raw) if discount_raw.isdigit() else 0,
    )


_OFFER_BOOKING_ERRORS = {
    "FIXA_OFFER_EXPIRED": ("offers.expired", "This offer is no longer available"),
    "FIXA_OFFER_SERVICE_PENDING": (
        "offers.service_booking_pending",
        "Finish the bundle you already booked this service for first",
    ),
}


def _offer_booking_guard_sql(offer_id: str, customer_sql: str) -> str:
    """Inside the accept tx: lock the offer, require it live, one open booking per customer.

    An open booking = this customer's non-cancelled service_deposit item of the offer,
    checkout not expired / abandoned, and not yet
    consumed by an order that priced the other members from it.
    """
    offer_sql = sql_uuid(offer_id, "offer_id")
    return f"""
DO $offer$
BEGIN
  PERFORM 1 FROM public.offers o
  WHERE o.id = {offer_sql}
    AND o.status = 'active'
    AND NOT o.paused_by_admin
    AND o.starts_at <= timezone('utc', now())
    AND (o.ends_at IS NULL OR o.ends_at > timezone('utc', now()))
  FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'FIXA_OFFER_EXPIRED:%', {sql_literal(offer_id)};
  END IF;
  PERFORM 1
  FROM public.order_items oi
  JOIN public.orders ord ON ord.id = oi.order_id
  LEFT JOIN public.checkout_groups cg ON cg.id = ord.checkout_group_id
  WHERE oi.offer_id = {offer_sql}
    AND oi.item_kind = 'service_deposit'
    AND ord.customer_id = {customer_sql}
    AND ord.status <> 'cancelled'
    AND coalesce(cg.status, '') NOT IN ('expired', 'abandoned')
    AND NOT EXISTS (
      SELECT 1
      FROM public.order_items used
      JOIN public.orders used_ord ON used_ord.id = used.order_id
      LEFT JOIN public.checkout_groups used_cg ON used_cg.id = used_ord.checkout_group_id
      WHERE used.offer_snapshot ->> 'service_order_item_id' = oi.id::text
        AND used.item_kind <> 'service_deposit'
        AND used_ord.status <> 'cancelled'
        AND coalesce(used_cg.status, '') NOT IN ('expired', 'abandoned')
    );
  IF FOUND THEN
    RAISE EXCEPTION 'FIXA_OFFER_SERVICE_PENDING:%', {sql_literal(offer_id)};
  END IF;
END
$offer$;
"""


def _offer_guard_error(error: str | None) -> AppError | None:
    for marker, (code, message) in _OFFER_BOOKING_ERRORS.items():
        if error and marker in error:
            return AppError(
                code=code,
                message=message,
                http_status=409,
                details={"message_key": code, "retry": False},
            )
    return None


def _price_changed() -> AppError:
    return AppError(
        code="service.price_changed",
        message="The provider has changed this price",
        http_status=409,
        details={"message_key": "services.accept.errors.priceChanged"},
    )


def accept_quote(
    service_client: ServiceRoleClient,
    *,
    job_id: str,
    quote_id: str,
    customer_id: str,
    offer: ServiceBookingPrice | None = None,
    expected_total_ngwee: int | None = None,
) -> AcceptResult:
    """Accept a quote → create the deposit money spine (one order, single snapshot).

    ``offer`` (direct booking of a bundle's service only): the quote amount is
    already the bundle-allocated price, so deposit, escrow and the 12% commission
    snapshot all read what is paid; the offer terms are frozen on the deposit
    item and the offer row is locked + re-checked inside the transaction.

    Owner-scoped: only the job's customer may accept. Idempotent per quote via the
    checkout-group idempotency key. The deposit is charged through the standard M08
    checkout/payment path (the returned checkout_group is payable = deposit_ngwee).
    """
    _ = service_client  # DB access via run_sql_script (SUPABASE_DB_URL), like the spine.

    job = _load_job(job_id)
    if job is None:
        raise AppError(code="not_found", message="Job not found", http_status=404)
    job_customer_id, job_status = job
    if job_customer_id != customer_id:
        raise AppError(
            code="forbidden",
            message="Only the job owner may accept a quote",
            http_status=403,
            details={"message_key": "services.accept.errors.notOwner"},
        )
    replay = _load_existing_accept(quote_id)
    if replay is not None:
        if replay.job_id != job_id:
            raise AppError(code="forbidden", message="Quote/job mismatch", http_status=403)
        return replay

    if job_status not in ACCEPTABLE_JOB_STATUSES:
        raise AppError(
            code="invalid_transition",
            message="Job is not open for acceptance",
            http_status=409,
            details={"status": job_status},
        )

    quote = _load_quote(quote_id)
    if quote is None:
        raise AppError(code="not_found", message="Quote not found", http_status=404)
    quote_job_id, provider_vendor_id, total_job_ngwee, quote_status, provider_owner_user_id = quote
    if quote_job_id != job_id:
        raise AppError(
            code="validation_error",
            message="Quote does not belong to this job",
            http_status=422,
            details={"message_key": "services.accept.errors.mismatch"},
        )
    if quote_status != "submitted":
        raise AppError(
            code="invalid_transition",
            message="Only submitted quotes can be accepted",
            http_status=409,
            details={"status": quote_status},
        )

    if expected_total_ngwee is not None and expected_total_ngwee != total_job_ngwee:
        raise _price_changed()

    deposit_pct = read_service_deposit_pct()
    rate_bps = _read_service_commission_bps()
    deposit_ngwee = compute_deposit_ngwee(total_job_ngwee=total_job_ngwee, deposit_pct=deposit_pct)
    balance_ngwee = total_job_ngwee - deposit_ngwee
    snapshot = build_service_commission_snapshot(
        total_job_ngwee=total_job_ngwee,
        rate_bps=rate_bps,
        job_id=job_id,
        quote_id=quote_id,
    )
    commission_ngwee = compute_order_commission(snapshot).commission_ngwee

    checkout_group_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    deposit_item_id = str(uuid.uuid4())

    idem_sql = sql_literal(accept_idempotency_key(quote_id))
    cg_sql = sql_uuid(checkout_group_id, "checkout_group_id")
    order_sql = sql_uuid(order_id, "order_id")
    item_sql = sql_uuid(deposit_item_id, "order_item_id")
    vendor_sql = sql_uuid(provider_vendor_id, "vendor_id")
    customer_sql = sql_uuid(customer_id, "customer_id")
    job_sql = sql_uuid(job_id, "job_id")
    quote_sql = sql_uuid(quote_id, "quote_id")
    snapshot_sql = _sql_json(snapshot)

    offer_guard_sql = ""
    offer_columns_sql = ""
    offer_values_sql = ""
    if offer is not None:
        if offer.final_total_ngwee != total_job_ngwee:
            raise AppError(
                code="offers.invalid_allocation",
                message="Offer pricing does not match the quote",
                http_status=409,
            )
        offer_guard_sql = _offer_booking_guard_sql(offer.offer_id, customer_sql)
        offer_columns_sql = (
            ", offer_id, offer_snapshot, list_unit_price_ngwee, offer_discount_ngwee"
        )
        offer_values_sql = (
            f", {sql_uuid(offer.offer_id, 'offer_id')}, {_sql_json(offer.snapshot)}::jsonb"
            f", {int(offer.list_total_ngwee)}, {int(offer.discount_ngwee)}"
        )

    close_other_prices = close_other_prices_sql(job_sql=job_sql, chosen_quote_sql=quote_sql)
    script = f"""
BEGIN;
DO $accept$
DECLARE
 v_quote_expires_at timestamptz;
 v_amount_ngwee bigint;
BEGIN
 PERFORM 1 FROM public.jobs WHERE id={job_sql} AND customer_id={customer_sql}
   AND status IN ('open','quoted') FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'job no longer available for acceptance'; END IF;
 PERFORM 1 FROM public.vendors WHERE id={vendor_sql} AND status='active' FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION '{PROVIDER_UNAVAILABLE_ERROR}'; END IF;
 SELECT expires_at, amount_ngwee INTO v_quote_expires_at, v_amount_ngwee FROM public.job_quotes
   WHERE id={quote_sql} AND job_id={job_sql} AND status='submitted' FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'quote no longer available for acceptance'; END IF;
 IF v_quote_expires_at IS NOT NULL AND v_quote_expires_at <= clock_timestamp() THEN
   RAISE EXCEPTION '{QUOTE_EXPIRED_AT_ACCEPT_ERROR}';
 END IF;
 IF v_amount_ngwee <> {int(total_job_ngwee)} THEN
   RAISE EXCEPTION '{QUOTE_PRICE_CHANGED_ERROR}';
 END IF;
END $accept$;
INSERT INTO public.checkout_groups (
  id, customer_id, idempotency_key, subtotal_ngwee, delivery_fee_ngwee, total_ngwee, status
) VALUES (
  {cg_sql}, {customer_sql}, {idem_sql}, {deposit_ngwee}, 0, {deposit_ngwee}, 'pending'
);
INSERT INTO public.orders (
  id, checkout_group_id, vendor_id, customer_id, status, fulfilment,
  delivery_fee_ngwee, cod, commission_snapshot
) VALUES (
  {order_sql}, {cg_sql}, {vendor_sql}, {customer_sql}, 'placed', '{SERVICE_FULFILMENT}',
  0, false, {snapshot_sql}::jsonb
);
{offer_guard_sql}
INSERT INTO public.order_items (
  id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot{offer_columns_sql}
) VALUES (
  {item_sql}, {order_sql}, 'service_deposit', 1, {deposit_ngwee}, NULL{offer_values_sql}
);
INSERT INTO public.order_item_services (order_item_id, job_id, quote_id)
VALUES ({item_sql}, {job_sql}, {quote_sql});
UPDATE public.job_quotes SET status = 'accepted'
  WHERE id = {quote_sql} AND status = 'submitted';
{close_other_prices}
UPDATE public.jobs SET status = 'accepted'
  WHERE id = {job_sql} AND status IN ('open', 'quoted');
-- The obligation function validates the accepted quote. These updates and
-- obligation creation remain inside the same BEGIN/COMMIT transaction.
SELECT public.create_service_payment_obligations(
 {order_sql}, {job_sql}, {customer_sql}, {total_job_ngwee}, {deposit_ngwee});
COMMIT;
"""
    result = run_sql_script(script)
    if not result.ok:
        # A concurrent same-quote accept may lose at the job lock before any
        # unique constraint fires. Replay only this owner's already-linked job.
        replay = _load_existing_accept(quote_id)
        if replay is not None and replay.job_id == job_id:
            return replay
        offer_error = _offer_guard_error(result.error)
        if offer_error is not None:
            raise offer_error
        if result.error and QUOTE_PRICE_CHANGED_ERROR in result.error:
            raise _price_changed()
        if result.error and result.error.splitlines()[0].strip() == QUOTE_EXPIRED_AT_ACCEPT_ERROR:
            raise AppError(
                code="invalid_transition",
                message="Quote has expired",
                http_status=409,
                details={"status": "expired"},
            )
        if result.error and PROVIDER_UNAVAILABLE_ERROR in result.error:
            raise provider_unavailable()
        raise AppError(
            code="internal_error",
            message="Failed to accept quote",
            http_status=500,
            details={"error": result.error},
        )

    return AcceptResult(
        job_id=job_id,
        quote_id=quote_id,
        checkout_group_id=checkout_group_id,
        order_id=order_id,
        vendor_id=provider_vendor_id,
        deposit_order_item_id=deposit_item_id,
        total_job_ngwee=total_job_ngwee,
        deposit_ngwee=deposit_ngwee,
        balance_ngwee=balance_ngwee,
        commission_ngwee=commission_ngwee,
        commission_rate_bps=rate_bps,
        replayed=False,
        offer_discount_ngwee=offer.discount_ngwee if offer is not None else 0,
    )


def create_balance_item(order_id: str) -> BalanceItemResult:
    """Compatibility read only; balance invoicing belongs to confirm_funded_service."""
    order_sql = sql_uuid(order_id, "order_id")
    result = run_sql_script(
        f"SELECT id::text || '|' || unit_price_ngwee::text "
        f"FROM public.order_items WHERE order_id={order_sql} "
        "AND item_kind='service_balance';"
    )
    if not result.ok or len(result.rows) != 1:
        raise AppError(
            code="service.balance_not_acknowledged",
            message="Acknowledge service work before invoicing the balance",
            http_status=409,
        )
    item_id, amount = result.rows[0].split("|", 1)
    return BalanceItemResult(
        order_id=order_id, balance_order_item_id=item_id, balance_ngwee=int(amount), created=False
    )
