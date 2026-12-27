"""Double-entry posting templates — the sole write path for ledger postings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.schemas.base import parse_ngwee

PLATFORM_ACCOUNT_KINDS = frozenset(
    {
        "platform_cash",
        "escrow",
        "commission_revenue",
        "fees",
        "delivery_revenue",
        "door_payment_suspense",
        "marketing_expense",
    }
)
VENDOR_ACCOUNT_KINDS = frozenset({"vendor_payable", "cod_receivable", "organiser_receivable"})


class LedgerTemplate(StrEnum):
    CHARGE_RECEIVED = "charge_received"
    ESCROW_HOLD = "escrow_hold"
    COMMISSION_CAPTURE = "commission_capture"
    RELEASE_TO_VENDOR = "release_to_vendor"
    PAYOUT_EXECUTED = "payout_executed"
    REFUND_LANE1 = "refund_lane1"
    REFUND_LANE2 = "refund_lane2"
    COD_COLLECTED = "cod_collected"
    CLAWBACK = "clawback"
    REFUND_REVERSAL = "refund_reversal"
    LENCO_FEE = "lenco_fee"
    DELIVERY_FEE_CAPTURE = "delivery_fee_capture"
    COD_COLLECTED_BY_VENDOR = "cod_collected_by_vendor"
    DELIVERY_FEE_VENDOR_CHARGE = "delivery_fee_vendor_charge"
    DELIVERY_FEE_PLATFORM_SUBSIDY = "delivery_fee_platform_subsidy"
    DOOR_PAYMENT_COLLECTED = "door_payment_collected"
    DOOR_PAYMENT_EXCEPTION = "door_payment_exception"
    LATE_COLLECTION_REFUND = "late_collection_refund"
    EVENT_ADVANCE_RECOVERY = "event_advance_recovery"
    ORGANISER_RECEIVABLE_OFFSET = "organiser_receivable_offset"
    ORGANISER_RECEIVABLE_REPAID = "organiser_receivable_repaid"
    COUPON_FUNDING = "coupon_funding"
    HAND_REFUND = "hand_refund"


@dataclass(frozen=True, slots=True)
class AccountRef:
    """Chart-of-accounts reference resolved to a ledger_accounts row at post time."""

    kind: str
    vendor_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind in VENDOR_ACCOUNT_KINDS and self.vendor_id is None:
            msg = f"vendor_id is required for account kind {self.kind!r}"
            raise ValueError(msg)
        if self.kind in PLATFORM_ACCOUNT_KINDS and self.vendor_id is not None:
            msg = f"vendor_id must be null for platform account kind {self.kind!r}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class PostingLeg:
    account: AccountRef
    amount_ngwee: int


@dataclass(frozen=True, slots=True)
class TemplateResult:
    kind: str
    legs: tuple[PostingLeg, ...]
    checkout_group_id: str | None = None
    order_id: str | None = None
    payment_id: str | None = None
    payout_id: str | None = None
    refund_id: str | None = None


def commission_ngwee_from_bps(*, gross_ngwee: int, commission_bps: int) -> int:
    """Integer-exact bps → ngwee (no float)."""
    gross = parse_ngwee(gross_ngwee)
    if commission_bps < 0:
        msg = "commission_bps must be non-negative"
        raise ValueError(msg)
    return (gross * commission_bps) // 10_000


def _assert_balanced(legs: tuple[PostingLeg, ...]) -> None:
    total = sum(leg.amount_ngwee for leg in legs)
    if total != 0:
        msg = f"posting legs must sum to zero (got {total} ngwee)"
        raise ValueError(msg)
    if not legs:
        msg = "posting legs must not be empty"
        raise ValueError(msg)
    for leg in legs:
        if leg.amount_ngwee == 0:
            msg = "posting leg amount_ngwee must be non-zero"
            raise ValueError(msg)


def charge_received(*, gross_ngwee: int) -> TemplateResult:
    """Payment confirmed — Lenco collection credited to platform cash and held in escrow.

    Debit platform_cash (+gross).
    Credit escrow (−gross).
    """
    gross = parse_ngwee(gross_ngwee)
    legs = (
        PostingLeg(AccountRef("platform_cash"), gross),
        PostingLeg(AccountRef("escrow"), -gross),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.CHARGE_RECEIVED, legs=legs)


def escrow_hold(*, order_amount_ngwee: int) -> TemplateResult:
    """Order-level escrow reservation after checkout payment (per-order allocation).

    Debit platform_cash (+order_amount).
    Credit escrow (−order_amount).
    """
    amount = parse_ngwee(order_amount_ngwee)
    legs = (
        PostingLeg(AccountRef("platform_cash"), amount),
        PostingLeg(AccountRef("escrow"), -amount),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.ESCROW_HOLD, legs=legs)


def commission_capture(*, gross_ngwee: int, commission_bps: int) -> TemplateResult:
    """Capture platform commission from escrow at release time.

    Debit escrow (+commission).
    Credit commission_revenue (−commission).

    Commission is computed from gross via integer bps math.
    """
    gross = parse_ngwee(gross_ngwee)
    commission = commission_ngwee_from_bps(gross_ngwee=gross, commission_bps=commission_bps)
    if commission <= 0 or commission > gross:
        msg = "commission must be positive and not exceed gross"
        raise ValueError(msg)
    legs = (
        PostingLeg(AccountRef("escrow"), commission),
        PostingLeg(AccountRef("commission_revenue"), -commission),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.COMMISSION_CAPTURE, legs=legs)


def release_to_vendor(*, net_ngwee: int, vendor_id: str) -> TemplateResult:
    """Release net vendor share from escrow to vendor payable.

    Debit escrow (+net).
    Credit vendor_payable (vendor) (−net).
    """
    net = parse_ngwee(net_ngwee)
    legs = (
        PostingLeg(AccountRef("escrow"), net),
        PostingLeg(AccountRef("vendor_payable", vendor_id), -net),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.RELEASE_TO_VENDOR, legs=legs)


def payout_executed(
    *, amount_ngwee: int, vendor_id: str, fee_recovered_ngwee: int = 0
) -> TemplateResult:
    """Vendor payout sent via Lenco — clear payable and reduce platform cash.

    ``amount_ngwee`` is the GROSS payout (what leaves vendor_payable).

    Debit vendor_payable (vendor) (+amount).
    Credit platform_cash (−(amount − fee_recovered)) — what is transferred to the vendor.
    Credit fees (−fee_recovered) — the Lenco transfer fee deducted from the vendor.
        The actual Lenco fee is booked separately (``lenco_fee``: debit fees, credit
        platform_cash), so the two net to zero on ``fees`` and ``platform_cash`` falls by
        exactly amount (net sent + fee Lenco charges). 0 = platform absorbs the fee.
    """
    amount = parse_ngwee(amount_ngwee)
    fee = parse_ngwee(fee_recovered_ngwee) if fee_recovered_ngwee else 0
    if fee >= amount and fee > 0:
        raise ValueError("fee_recovered_ngwee must be smaller than the payout amount")
    legs: tuple[PostingLeg, ...] = (
        PostingLeg(AccountRef("vendor_payable", vendor_id), amount),
        PostingLeg(AccountRef("platform_cash"), -(amount - fee)),
    )
    if fee:
        legs = (*legs, PostingLeg(AccountRef("fees"), -fee))
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.PAYOUT_EXECUTED, legs=legs)


def _promo_return(promo_return_ngwee: int) -> int:
    """Platform-funded coupon share handed back to marketing_expense (0 = none)."""
    return 0 if promo_return_ngwee == 0 else parse_ngwee(promo_return_ngwee)


def refund_lane1(*, refund_ngwee: int, promo_return_ngwee: int = 0) -> TemplateResult:
    """Lane 1 full refund (faulty/wrong) — return funds from escrow to platform cash.

    Debit escrow (+refund + promo_return).
    Credit platform_cash (−refund) — what the customer actually paid.
    Credit marketing_expense (−promo_return) — the platform-funded coupon share
    that topped escrow up at collection goes back where it came from.
    """
    refund = parse_ngwee(refund_ngwee)
    promo = _promo_return(promo_return_ngwee)
    legs: tuple[PostingLeg, ...] = (
        PostingLeg(AccountRef("escrow"), refund + promo),
        PostingLeg(AccountRef("platform_cash"), -refund),
    )
    if promo:
        legs = (*legs, PostingLeg(AccountRef("marketing_expense"), -promo))
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.REFUND_LANE1, legs=legs)


def refund_lane2(
    *,
    escrow_release_ngwee: int,
    refund_to_customer_ngwee: int,
    vendor_retained_ngwee: int,
    restocking_fee_ngwee: int,
    vendor_id: str,
    promo_return_ngwee: int = 0,
) -> TemplateResult:
    """Lane 2 change-of-mind refund with deductions.

    ``promo_return_ngwee`` (platform-funded coupon share) is drained from escrow
    on top of ``escrow_release`` and credited back to marketing_expense.

    Debit escrow (+escrow_release).
    Credit platform_cash (−refund_to_customer).
    Credit vendor_payable (vendor) (−vendor_retained).
    Credit commission_revenue (−restocking_fee).

    Callers must ensure escrow_release = refund_to_customer + vendor_retained + restocking_fee.
    """
    release = parse_ngwee(escrow_release_ngwee)
    refund = parse_ngwee(refund_to_customer_ngwee)
    retained = parse_ngwee(vendor_retained_ngwee)
    restocking = parse_ngwee(restocking_fee_ngwee)
    if release != refund + retained + restocking:
        msg = "escrow_release must equal refund + vendor_retained + restocking_fee"
        raise ValueError(msg)
    promo = _promo_return(promo_return_ngwee)
    candidates = (
        PostingLeg(AccountRef("escrow"), release + promo),
        PostingLeg(AccountRef("platform_cash"), -refund),
        PostingLeg(AccountRef("vendor_payable", vendor_id), -retained),
        PostingLeg(AccountRef("commission_revenue"), -restocking),
        PostingLeg(AccountRef("marketing_expense"), -promo),
    )
    # A posting leg must be non-zero: pickup orders (no outbound delivery, no return
    # transport) retain 0 for the vendor, and a 0% restocking fee posts none. Drop
    # zero legs; the remaining legs still balance (escrow = refund + retained + fee).
    legs = tuple(leg for leg in candidates if leg.amount_ngwee != 0)
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.REFUND_LANE2, legs=legs)


def cod_collected(*, collected_ngwee: int, vendor_id: str) -> TemplateResult:
    """COD cash collected at delivery — clear vendor COD receivable.

    Debit platform_cash (+collected).
    Credit cod_receivable (vendor) (−collected).
    """
    collected = parse_ngwee(collected_ngwee)
    legs = (
        PostingLeg(AccountRef("platform_cash"), collected),
        PostingLeg(AccountRef("cod_receivable", vendor_id), -collected),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.COD_COLLECTED, legs=legs)


def clawback(
    *,
    clawback_ngwee: int,
    vendor_id: str,
    delivery_fee_ngwee: int = 0,
    promo_return_ngwee: int = 0,
    commission_return_ngwee: int = 0,
) -> TemplateResult:
    """Post-release refund clawback — recover funds from vendor payable.

    ``commission_return_ngwee``: the commission Convergeo captured on the refunded item.
    Convergeo gives it back itself (debit commission_revenue), so the vendor is clawed
    for the item price minus that commission, i.e. only the net it was actually paid.

    Debit vendor_payable (vendor) (+clawback − delivery_fee).
    Debit delivery_revenue (+delivery_fee) — the refunded delivery fee the platform
    captured at release (never vendor money, so never clawed from the vendor).
    Credit platform_cash (−clawback).
    With ``promo_return_ngwee`` (platform-funded coupon share, released to the
    vendor at full price): also debit vendor_payable and credit marketing_expense
    by that share, so the vendor gives back the full item price it received.
    """
    amount = parse_ngwee(clawback_ngwee)
    promo = _promo_return(promo_return_ngwee)
    fee = 0 if delivery_fee_ngwee == 0 else parse_ngwee(delivery_fee_ngwee)
    if fee > amount:
        msg = "delivery_fee_ngwee must not exceed clawback_ngwee"
        raise ValueError(msg)
    commission_back = 0 if commission_return_ngwee == 0 else parse_ngwee(commission_return_ngwee)
    if fee + commission_back > amount:
        msg = "delivery fee plus commission return must not exceed clawback_ngwee"
        raise ValueError(msg)
    vendor_part = amount - fee - commission_back
    debit_legs: list[PostingLeg] = []
    if vendor_part > 0:
        debit_legs.append(PostingLeg(AccountRef("vendor_payable", vendor_id), vendor_part))
    if fee > 0:
        debit_legs.append(PostingLeg(AccountRef("delivery_revenue"), fee))
    if commission_back > 0:
        debit_legs.append(PostingLeg(AccountRef("commission_revenue"), commission_back))
    legs = (*debit_legs, PostingLeg(AccountRef("platform_cash"), -amount))
    if promo:
        legs = (
            *legs,
            PostingLeg(AccountRef("vendor_payable", vendor_id), promo),
            PostingLeg(AccountRef("marketing_expense"), -promo),
        )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.CLAWBACK, legs=legs)


def hand_refund(
    *,
    vendor_id: str,
    vendor_net_ngwee: int,
    commission_ngwee: int,
    delivery_ngwee: int = 0,
    shop_delivery_credit_ngwee: int = 0,
) -> TemplateResult:
    """Refund sent by hand (Mobile Money from the business number) on a cash order.

    Escrow is NOT touched: a cash order's escrow was already released when the cash was
    booked as collected (#1538 — never push escrow negative).

    Debit vendor_payable (vendor) (+vendor_net) — the shop gives back its net earning on
    the returned item (item price minus commission); may push the balance positive, which
    is offset against its next payouts.
    Debit commission_revenue (+commission) — Convergeo absorbs its commission.
    Debit delivery_revenue (+delivery) — shop-fault returns only; the shop pays K0.
    Credit platform_cash (−total) — the refund the business sent.

    ``shop_delivery_credit_ngwee`` (shop-fault returns on an order whose free delivery the
    shop funded): gives the shop back the delivery charge it carried, so it pays K0 for
    delivery. Credit vendor_payable (−credit), debit delivery_revenue (+credit); no cash
    moves because the buyer paid no delivery fee.
    """
    net = parse_ngwee(vendor_net_ngwee)
    commission = parse_ngwee(commission_ngwee)
    delivery = 0 if delivery_ngwee == 0 else parse_ngwee(delivery_ngwee)
    credit = 0 if shop_delivery_credit_ngwee == 0 else parse_ngwee(shop_delivery_credit_ngwee)
    total = net + commission + delivery
    if total <= 0:
        msg = "hand refund must be positive"
        raise ValueError(msg)
    legs: list[PostingLeg] = []
    # One leg per account (a credit nets against the net earning taken back).
    if net - credit != 0:
        legs.append(PostingLeg(AccountRef("vendor_payable", vendor_id), net - credit))
    if commission > 0:
        legs.append(PostingLeg(AccountRef("commission_revenue"), commission))
    if delivery + credit > 0:
        legs.append(PostingLeg(AccountRef("delivery_revenue"), delivery + credit))
    legs.append(PostingLeg(AccountRef("platform_cash"), -total))
    result = tuple(legs)
    _assert_balanced(result)
    return TemplateResult(kind=LedgerTemplate.HAND_REFUND, legs=result)


def refund_reversal(*, original_legs: tuple[PostingLeg, ...]) -> TemplateResult:
    """Compensating entry for a refund whose customer payout definitively failed.

    Negates every leg of the original refund posting (``refund_lane1`` /
    ``refund_lane2`` / ``clawback``) so escrow / vendor_payable / platform_cash
    return to where they were before the refund decision. The original rows are
    never mutated (immutable ledger) — this is a new balanced transaction.
    """
    if not original_legs:
        msg = "original_legs must not be empty"
        raise ValueError(msg)
    legs = tuple(
        PostingLeg(leg.account, -parse_ngwee_signed(leg.amount_ngwee)) for leg in original_legs
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.REFUND_REVERSAL, legs=legs)


def lenco_fee(*, fee_ngwee: int) -> TemplateResult:
    """Provider fee Lenco deducts from our merchant account (bearer=merchant).

    Never used for a customer-borne collection fee (bearer=customer): Lenco then
    settles the full amount and there is no platform expense to book.

    Debit fees (+fee) — platform expense.
    Credit platform_cash (−fee) — the Lenco balance is lower by the fee.

    Booking this keeps ``platform_cash`` equal to the Lenco available balance so
    the daily reconciliation report can come out clean.
    """
    fee = parse_ngwee(fee_ngwee)
    legs = (
        PostingLeg(AccountRef("fees"), fee),
        PostingLeg(AccountRef("platform_cash"), -fee),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.LENCO_FEE, legs=legs)


def delivery_fee_capture(*, delivery_fee_ngwee: int) -> TemplateResult:
    """Move the customer's delivery fee out of escrow to platform delivery revenue.

    The platform books and pays the courier (D16), so the fee is platform income,
    never part of the vendor's release.

    Debit escrow (+fee).
    Credit delivery_revenue (−fee).
    """
    fee = parse_ngwee(delivery_fee_ngwee)
    if fee <= 0:
        msg = "delivery_fee_ngwee must be positive"
        raise ValueError(msg)
    legs = (
        PostingLeg(AccountRef("escrow"), fee),
        PostingLeg(AccountRef("delivery_revenue"), -fee),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.DELIVERY_FEE_CAPTURE, legs=legs)


def cod_collected_by_vendor(*, collected_ngwee: int, vendor_id: str) -> TemplateResult:
    """COD cash taken by the vendor at its own counter (pickup) — never platform cash.

    The vendor already holds the cash, so it is booked against what the platform
    owes the vendor: after the usual capture + release the vendor's payable shows
    the commission (and any delivery fee) the vendor owes the platform.

    Debit vendor_payable (vendor) (+collected).
    Credit cod_receivable (vendor) (−collected).
    """
    collected = parse_ngwee(collected_ngwee)
    legs = (
        PostingLeg(AccountRef("vendor_payable", vendor_id), collected),
        PostingLeg(AccountRef("cod_receivable", vendor_id), -collected),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.COD_COLLECTED_BY_VENDOR, legs=legs)


def delivery_fee_vendor_charge(*, funded_ngwee: int, vendor_id: str) -> TemplateResult:
    """Vendor-funded "free delivery" on a platform courier (logistics phase 1).

    The customer paid no delivery fee; the vendor promised free delivery, so the
    zone fee is charged against what the platform owes the vendor and booked as
    delivery income that pays the rider.

    Debit vendor_payable (vendor) (+fee).
    Credit delivery_revenue (−fee).
    """
    fee = parse_ngwee(funded_ngwee)
    if fee <= 0:
        msg = "funded_ngwee must be positive"
        raise ValueError(msg)
    legs = (
        PostingLeg(AccountRef("vendor_payable", vendor_id), fee),
        PostingLeg(AccountRef("delivery_revenue"), -fee),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.DELIVERY_FEE_VENDOR_CHARGE, legs=legs)


def delivery_fee_platform_subsidy(*, funded_ngwee: int) -> TemplateResult:
    """Automatic free delivery funded from commission (logistics phase 1).

    Reclassifies part of the commission the platform earned into delivery
    income, so every delivered order books its whole delivery cost as
    delivery_revenue (which pays the rider) and the subsidy is visible.

    Debit commission_revenue (+fee).
    Credit delivery_revenue (−fee).
    """
    fee = parse_ngwee(funded_ngwee)
    if fee <= 0:
        msg = "funded_ngwee must be positive"
        raise ValueError(msg)
    legs = (
        PostingLeg(AccountRef("commission_revenue"), fee),
        PostingLeg(AccountRef("delivery_revenue"), -fee),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.DELIVERY_FEE_PLATFORM_SUBSIDY, legs=legs)


def door_payment_collected(*, collected_ngwee: int, vendor_id: str) -> TemplateResult:
    """Pay at the door: mobile money confirmed by Lenco at delivery.

    Same legs as ``cod_collected`` (the money reaches Convergeo's Lenco account,
    not a rider's pocket), with its own kind so reconciliation can tell mobile
    money from remitted cash. Posted under the order's ``cod-collect-*`` key, so
    cash and mobile money can never both settle one order.

    Debit platform_cash (+collected).
    Credit cod_receivable (vendor) (−collected).
    """
    collected = parse_ngwee(collected_ngwee)
    legs = (
        PostingLeg(AccountRef("platform_cash"), collected),
        PostingLeg(AccountRef("cod_receivable", vendor_id), -collected),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.DOOR_PAYMENT_COLLECTED, legs=legs)


def door_payment_exception(*, received_ngwee: int) -> TemplateResult:
    """Pay at the door: money received that cannot settle its order.

    Order cancelled, already settled, or a wrong amount. The money is real (it
    is in the Lenco account), so it is booked, but to a suspense account until
    ops refunds it by payout. It never touches escrow or the vendor.

    Debit platform_cash (+received).
    Credit door_payment_suspense (−received).
    """
    received = parse_ngwee(received_ngwee)
    legs = (
        PostingLeg(AccountRef("platform_cash"), received),
        PostingLeg(AccountRef("door_payment_suspense"), -received),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.DOOR_PAYMENT_EXCEPTION, legs=legs)


def late_collection_refund(*, refund_ngwee: int) -> TemplateResult:
    """Refund of a late collection that was parked in ``door_payment_suspense``.

    The cash was booked by ``door_payment_exception`` (platform_cash in, suspense
    out). Paying it back to the payer clears suspense; escrow and the vendor are never
    touched, so a live order can never have this money released to its vendor.

    Debit door_payment_suspense (+refund).
    Credit platform_cash (−refund).
    """
    refund = parse_ngwee(refund_ngwee)
    legs = (
        PostingLeg(AccountRef("door_payment_suspense"), refund),
        PostingLeg(AccountRef("platform_cash"), -refund),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.LATE_COLLECTION_REFUND, legs=legs)


def event_advance_recovery(
    *, advance_ngwee: int, platform_restore_ngwee: int, vendor_id: str
) -> TemplateResult:
    """Cancelled event with a released pre-event advance: refill the order's escrow.

    The organiser's advance becomes a receivable (the organiser owes it back under
    the advance undertaking) and the platform hands back the commission / platform
    fee it captured on a sale that did not happen, so the buyer is refunded in full
    from escrow (i.e. from platform funds).

    Debit organiser_receivable (vendor) (+advance).
    Debit commission_revenue (+platform_restore), when non-zero.
    Credit escrow (−advance − platform_restore).
    """
    advance = parse_ngwee(advance_ngwee)
    if advance <= 0:
        msg = "advance_ngwee must be positive"
        raise ValueError(msg)
    restore = 0 if platform_restore_ngwee == 0 else parse_ngwee(platform_restore_ngwee)
    debit_legs: list[PostingLeg] = [
        PostingLeg(AccountRef("organiser_receivable", vendor_id), advance)
    ]
    if restore > 0:
        debit_legs.append(PostingLeg(AccountRef("commission_revenue"), restore))
    legs = (*debit_legs, PostingLeg(AccountRef("escrow"), -(advance + restore)))
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.EVENT_ADVANCE_RECOVERY, legs=legs)


def organiser_receivable_offset(*, amount_ngwee: int, vendor_id: str) -> TemplateResult:
    """Net an organiser's advance debt against money the platform owes them.

    Debit vendor_payable (vendor) (+amount).
    Credit organiser_receivable (vendor) (−amount).
    """
    amount = parse_ngwee(amount_ngwee)
    legs = (
        PostingLeg(AccountRef("vendor_payable", vendor_id), amount),
        PostingLeg(AccountRef("organiser_receivable", vendor_id), -amount),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.ORGANISER_RECEIVABLE_OFFSET, legs=legs)


def organiser_receivable_repaid(*, amount_ngwee: int, vendor_id: str) -> TemplateResult:
    """Organiser repaid an advance debt in cash (confirmed by finance).

    Debit platform_cash (+amount).
    Credit organiser_receivable (vendor) (−amount).
    """
    amount = parse_ngwee(amount_ngwee)
    legs = (
        PostingLeg(AccountRef("platform_cash"), amount),
        PostingLeg(AccountRef("organiser_receivable", vendor_id), -amount),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.ORGANISER_RECEIVABLE_REPAID, legs=legs)


def coupon_funding(*, discount_ngwee: int) -> TemplateResult:
    """Platform-funded coupon: top escrow up to the full price at collection.

    Debit marketing_expense (+discount).
    Credit escrow (−discount).
    """
    discount = parse_ngwee(discount_ngwee)
    legs = (
        PostingLeg(AccountRef("marketing_expense"), discount),
        PostingLeg(AccountRef("escrow"), -discount),
    )
    _assert_balanced(legs)
    return TemplateResult(kind=LedgerTemplate.COUPON_FUNDING, legs=legs)


def parse_ngwee_signed(value: int) -> int:
    """Validate a signed (non-zero) integer ngwee posting amount — never float/bool."""
    if isinstance(value, bool) or not isinstance(value, int):
        msg = "posting amount must be integer ngwee"
        raise TypeError(msg)
    if value == 0:
        msg = "posting amount must be non-zero"
        raise ValueError(msg)
    return value


TemplateFn = Callable[..., TemplateResult]

TEMPLATE_REGISTRY: dict[LedgerTemplate, TemplateFn] = {
    LedgerTemplate.CHARGE_RECEIVED: charge_received,
    LedgerTemplate.ESCROW_HOLD: escrow_hold,
    LedgerTemplate.COMMISSION_CAPTURE: commission_capture,
    LedgerTemplate.RELEASE_TO_VENDOR: release_to_vendor,
    LedgerTemplate.PAYOUT_EXECUTED: payout_executed,
    LedgerTemplate.REFUND_LANE1: refund_lane1,
    LedgerTemplate.REFUND_LANE2: refund_lane2,
    LedgerTemplate.COD_COLLECTED: cod_collected,
    LedgerTemplate.CLAWBACK: clawback,
    LedgerTemplate.REFUND_REVERSAL: refund_reversal,
    LedgerTemplate.LENCO_FEE: lenco_fee,
    LedgerTemplate.DELIVERY_FEE_CAPTURE: delivery_fee_capture,
    LedgerTemplate.COD_COLLECTED_BY_VENDOR: cod_collected_by_vendor,
    LedgerTemplate.DELIVERY_FEE_VENDOR_CHARGE: delivery_fee_vendor_charge,
    LedgerTemplate.DELIVERY_FEE_PLATFORM_SUBSIDY: delivery_fee_platform_subsidy,
    LedgerTemplate.DOOR_PAYMENT_COLLECTED: door_payment_collected,
    LedgerTemplate.DOOR_PAYMENT_EXCEPTION: door_payment_exception,
    LedgerTemplate.LATE_COLLECTION_REFUND: late_collection_refund,
    LedgerTemplate.EVENT_ADVANCE_RECOVERY: event_advance_recovery,
    LedgerTemplate.ORGANISER_RECEIVABLE_OFFSET: organiser_receivable_offset,
    LedgerTemplate.ORGANISER_RECEIVABLE_REPAID: organiser_receivable_repaid,
    LedgerTemplate.COUPON_FUNDING: coupon_funding,
    LedgerTemplate.HAND_REFUND: hand_refund,
}

ALL_TEMPLATES: tuple[LedgerTemplate, ...] = tuple(LedgerTemplate)
