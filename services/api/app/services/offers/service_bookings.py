"""Bundles that contain a service (W8): the booking prices its share of the set.

A service is not a cart line: it is booked on its own flow (``/services/{id}/book``
→ deposit order). For a bundle that contains a service the booking carries the
offer, so the customer pays the service's pro-rata share of the bundle price and
the other members (products, event tickets) are priced with that open booking
standing in the engine as an ``item_kind="service"`` line (key ``svc:<item id>``).

Money rules (all integer ngwee, same engine, same largest-remainder allocation):

* The booking quote amount IS the allocated price, so the commission snapshot
  (12% of the job value) and every escrow / refund path read what was paid.
* The booked price is frozen on the deposit order item (``offer_id``,
  ``offer_snapshot``, ``list_unit_price_ngwee``, ``offer_discount_ngwee``); the
  cart, checkout and placement never re-allocate it. If the live prices have
  drifted so the engine would no longer reproduce that exact share, the offer is
  skipped for the cart (customer pays list for the other lines) — fail safe.
* A booking stands in for the service only once its deposit is PAID (checkout
  group completed). An unpaid / expired / abandoned / cancelled booking never
  discounts anything, so the set cannot keep a discount for a service nobody paid.
* One booking pairs with ONE set of the other members. A booking is *pending*
  until an order that priced a set from it is placed (its lines carry
  ``offer_snapshot.service_order_item_id``). A customer may hold one open booking
  per offer at a time (paid and unconsumed, or unpaid and not yet expired), so a
  service-only discount cannot be repeated: the next one needs the set bought.
* Once a set has consumed a booking, the service order cannot be cancelled or
  rejected (orders/state.py): the booked share and the set are one bundle.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from app.errors import AppError
from app.services.cart.tickets import load_cart_ticket_lines
from app.services.offers.engine import (
    SERVICE_LINE_PREFIX,
    OfferDef,
    PricedCart,
    PricingLine,
    price_cart,
)
from app.services.offers.store import (
    customer_offer_use_counts,
    load_live_offer_rows,
    max_discount_pct,
    offers_enabled,
    per_customer_limits,
)

logger = logging.getLogger(__name__)

#: Key of the engine line for a booking that is being created right now.
NEW_BOOKING_KEY = f"{SERVICE_LINE_PREFIX}new"
TICKET_KEY_PREFIX = "ticket:"


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


@dataclass(frozen=True, slots=True)
class PendingServiceLine:
    """An open, paid-or-payable offer booking that stands in the engine."""

    order_item_id: str
    offer_id: str
    service_id: str
    vendor_id: str
    list_total_ngwee: int
    final_total_ngwee: int

    @property
    def key(self) -> str:
        return f"{SERVICE_LINE_PREFIX}{self.order_item_id}"

    def pricing_line(self) -> PricingLine:
        return PricingLine(
            key=self.key,
            listing_id=self.service_id,
            vendor_id=self.vendor_id,
            qty=1,
            unit_price_ngwee=self.list_total_ngwee,
            item_kind="service",
        )


@dataclass(frozen=True, slots=True)
class ServiceBookingPrice:
    """What the booking of a bundle's service costs, ready to freeze on the order."""

    offer_id: str
    service_id: str
    list_total_ngwee: int
    final_total_ngwee: int
    snapshot: dict[str, Any]

    @property
    def discount_ngwee(self) -> int:
        return self.list_total_ngwee - self.final_total_ngwee


def order_is_open(order: object) -> bool:
    """A non-cancelled order whose checkout did not expire / get abandoned."""
    if not isinstance(order, dict) or order.get("status") == "cancelled":
        return False
    group = order.get("checkout_groups")
    return not (isinstance(group, dict) and group.get("status") in ("expired", "abandoned"))


_ITEM_SELECT = (
    "id, offer_id, item_kind, offer_snapshot, "
    "orders!inner(id, customer_id, vendor_id, status, created_at, checkout_group_id, "
    "checkout_groups(status))"
)


def _customer_offer_item_rows(
    client: Any, *, customer_id: str, offer_ids: list[str]
) -> list[dict[str, Any]]:
    return _rows(
        client.table("order_items")
        .select(_ITEM_SELECT)
        .in_("offer_id", offer_ids)
        .eq("orders.customer_id", customer_id)
        .neq("orders.status", "cancelled")
        .execute()
    )


def _consumed_service_items(rows: Iterable[dict[str, Any]]) -> set[str]:
    consumed: set[str] = set()
    for row in rows:
        if row.get("item_kind") == "service_deposit" or not order_is_open(row.get("orders")):
            continue
        snapshot = row.get("offer_snapshot")
        linked = snapshot.get("service_order_item_id") if isinstance(snapshot, dict) else None
        if isinstance(linked, str) and linked:
            consumed.add(linked)
    return consumed


def booking_is_paid(order: object) -> bool:
    """Deposit collected: the booking's checkout group completed (payment success)."""
    group = order.get("checkout_groups") if isinstance(order, dict) else None
    return isinstance(group, dict) and group.get("status") == "completed"


def pending_service_lines_from_rows(
    rows: list[dict[str, Any]], *, require_paid: bool = True
) -> list[PendingServiceLine]:
    """Open, unconsumed offer bookings. ``require_paid`` False also lists unpaid ones."""
    consumed = _consumed_service_items(rows)
    pending: list[PendingServiceLine] = []
    for row in rows:
        order = row.get("orders")
        snapshot = row.get("offer_snapshot")
        if (
            row.get("item_kind") != "service_deposit"
            or not isinstance(order, dict)
            or not isinstance(snapshot, dict)
            or not order_is_open(order)
            or str(row.get("id")) in consumed
        ):
            continue
        if require_paid and not booking_is_paid(order):
            continue
        service_id = snapshot.get("service_id")
        listed = _int(snapshot.get("line_list_total_ngwee"))
        final = _int(snapshot.get("line_final_total_ngwee"))
        if (
            snapshot.get("kind") != "service"
            or not isinstance(service_id, str)
            or listed is None
            or final is None
            or listed <= 0
            or final <= 0
            or not isinstance(row.get("offer_id"), str)
        ):
            continue
        pending.append(
            PendingServiceLine(
                order_item_id=str(row["id"]),
                offer_id=str(row["offer_id"]),
                service_id=service_id,
                vendor_id=str(order.get("vendor_id")),
                list_total_ngwee=listed,
                final_total_ngwee=final,
            )
        )
    return pending


@dataclass(frozen=True, slots=True)
class OpenBooking:
    """A bundle service deposit still waiting for its set (from SQL)."""

    order_item_id: str
    order_id: str
    order_status: str
    paid: bool


def _open_bookings_error() -> AppError:
    return AppError(
        code="offers.open_service_bookings",
        message="A customer has booked a service in this bundle. Wait until it is used.",
        http_status=409,
        details={"message_key": "vendor.offers.errors.openServiceBookings"},
    )


def open_paid_service_bookings(client: Any, *, offer_id: str) -> list[OpenBooking]:
    """Open unconsumed bookings (any customer) that wait for ``offer_id``'s set.

    Unpaid but still payable ones count too: a USSD push in flight can complete
    after the vendor's change, which would strand the booking. Filtered in SQL
    (``offer_open_service_bookings``) so PostgREST's row cap cannot hide one.
    """
    response = client.rpc("offer_open_service_bookings", {"p_offer_id": offer_id}).execute()
    return [
        OpenBooking(
            order_item_id=str(row["order_item_id"]),
            order_id=str(row.get("order_id")),
            order_status=str(row.get("order_status")),
            paid=bool(row.get("paid")),
        )
        for row in _rows(response)
        if row.get("order_item_id")
    ]


def assert_no_open_paid_bookings(client: Any, offer_id: str) -> None:
    """Refuse a change that would strand a paid bundle service booking.

    A customer who paid a bundle's service deposit keeps the bundle price until
    they use the booking, so pausing, archiving or repricing the bundle waits.
    This is a fast pre-check; the write itself re-checks under the offer row lock
    (``guarded_offer_write``).
    """
    if open_paid_service_bookings(client, offer_id=offer_id):
        raise _open_bookings_error()


def guarded_offer_write(
    client: Any,
    *,
    offer_id: str,
    vendor_id: str | None,
    patch: dict[str, Any],
    items: list[dict[str, Any]] | None = None,
    enforce: bool,
) -> int:
    """Lock the offer, re-check its open bookings and write, in one transaction.

    ``enforce`` True raises ``offers.open_service_bookings`` (409) when a booking is
    open; False writes anyway and returns how many were open (admin override).
    ``items`` None leaves the item set alone. ``vendor_id`` scopes the lock to the
    owner; None is the admin path.
    """
    try:
        response = client.rpc(
            "offer_guarded_write",
            {
                "p_offer_id": offer_id,
                "p_vendor_id": vendor_id,
                "p_patch": patch,
                "p_items": items,
                "p_enforce": enforce,
            },
        ).execute()
    except Exception as exc:
        text = str(exc)
        if "OFFER_OPEN_SERVICE_BOOKINGS" in text:
            raise _open_bookings_error() from exc
        if "OFFER_GIFT_STOCK_BELOW_RESERVED" in text:
            raise AppError(
                code="offers.gift_stock_below_reserved",
                message="Gift stock cannot go below the gifts already reserved",
                http_status=422,
                details={
                    "message_key": "vendor.offers.errors.giftStockBelowReserved",
                    "field": "gift_stock_total",
                },
            ) from exc
        if "OFFER_NOT_FOUND" in text:
            from app.services.offers.manage import offer_not_found

            raise offer_not_found() from exc
        raise
    data = getattr(response, "data", None)
    if isinstance(data, list) and data:
        data = data[0]
    return data if isinstance(data, int) and not isinstance(data, bool) else 0


def customer_open_booking_offer_ids(client: Any, customer_id: str) -> list[str]:
    """Offers this customer holds an open PAID service booking for (live or not)."""
    deposits = _rows(
        client.table("order_items")
        .select("offer_id, orders!inner(customer_id, status)")
        .eq("item_kind", "service_deposit")
        .eq("orders.customer_id", customer_id)
        .neq("orders.status", "cancelled")
        .execute()
    )
    offer_ids = sorted({str(r["offer_id"]) for r in deposits if isinstance(r.get("offer_id"), str)})
    if not offer_ids:
        return []
    # Full rows (deposits AND the sets that consumed them) so consumed bookings drop out.
    rows = _customer_offer_item_rows(client, customer_id=customer_id, offer_ids=offer_ids)
    return sorted({line.offer_id for line in pending_service_lines_from_rows(rows)})


def load_pending_service_lines(
    client: Any, *, customer_id: str, offers: list[OfferDef]
) -> list[PendingServiceLine]:
    """Open offer bookings of ``customer_id`` for the live bundles that need a service."""
    wanted = sorted(
        {o.id for o in offers if any(i.item_kind == "service" for i in o.items)},
    )
    if not wanted:
        return []
    rows = _customer_offer_item_rows(client, customer_id=customer_id, offer_ids=wanted)
    live = {o.id: o for o in offers}
    return [
        line
        for line in pending_service_lines_from_rows(rows)
        if line.offer_id in live
        and any(
            i.item_kind == "service" and i.ref_id == line.service_id
            for i in live[line.offer_id].items
        )
    ]


def price_with_service_lines(
    lines: list[PricingLine],
    offers: list[OfferDef],
    pending: list[PendingServiceLine],
    *,
    max_discount_pct: int,
) -> PricedCart:
    """``price_cart`` with open service bookings standing in; they are stripped after.

    An offer whose engine share for its service line differs from the booked
    price is dropped and the cart re-priced (the customer pays list for the
    other lines; never a discount the booking did not price).
    """
    if not pending:
        return price_cart(lines, offers, max_discount_pct=max_discount_pct)
    by_key = {p.key: p for p in pending}
    service_lines = [p.pricing_line() for p in pending]
    working = list(offers)
    priced = price_cart([*lines, *service_lines], working, max_discount_pct=max_discount_pct)
    for _ in range(len(offers) + 1):
        stale = {
            a.offer_id
            for a in priced.applications
            for key in a.line_keys
            if key in by_key
            and priced.lines[key].final_total_ngwee != by_key[key].final_total_ngwee
        }
        if not stale:
            break
        logger.warning("offers.service_price_drift", extra={"offer_ids": sorted(stale)})
        working = [o for o in working if o.id not in stale]
        priced = price_cart([*lines, *service_lines], working, max_discount_pct=max_discount_pct)
    return strip_service_lines(priced, by_key)


def strip_service_lines(priced: PricedCart, by_key: dict[str, PendingServiceLine]) -> PricedCart:
    """Remove the stand-in lines; link each applied offer to the booking it consumed."""
    applications = []
    for application in priced.applications:
        service_keys = [k for k in application.line_keys if k in by_key]
        if not service_keys:
            applications.append(application)
            continue
        booked = by_key[service_keys[0]]
        service_discount = sum(
            priced.lines[k].discount_ngwee for k in service_keys if k in priced.lines
        )
        applications.append(
            replace(
                application,
                discount_ngwee=application.discount_ngwee - service_discount,
                line_keys=tuple(k for k in application.line_keys if k not in by_key),
                snapshot={**application.snapshot, "service_order_item_id": booked.order_item_id},
            )
        )
    return PricedCart(
        lines={k: v for k, v in priced.lines.items() if k not in by_key},
        gifts=priced.gifts,
        applications=tuple(applications),
    )


# --------------------------------------------------------------------------- #
# Booking side
# --------------------------------------------------------------------------- #


def _offer_error(code: str, message: str, status: int = 409, **details: Any) -> AppError:
    return AppError(
        code=code,
        message=message,
        http_status=status,
        details={"message_key": f"offers.errors.{code.split('.', 1)[-1]}", **details},
    )


def _cart_basket(client: Any, customer_id: str) -> list[PricingLine]:
    """The customer's active cart as engine lines (products + event tickets)."""
    carts = _rows(
        client.table("carts")
        .select("id")
        .eq("user_id", customer_id)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    if not carts:
        return []
    cart_id = str(carts[0]["id"])
    items = [
        row
        for row in _rows(
            client.table("cart_items")
            .select("id, listing_id, qty, unit_price_ngwee, rfq_thread_id")
            .eq("cart_id", cart_id)
            .execute()
        )
        if row.get("rfq_thread_id") is None
    ]
    listing_ids = sorted({str(row["listing_id"]) for row in items})
    vendors: dict[str, str] = {}
    if listing_ids:
        vendors = {
            str(row["id"]): str(row["vendor_id"])
            for row in _rows(
                client.table("vendor_listings")
                .select("id, vendor_id")
                .in_("id", listing_ids)
                .execute()
            )
        }
    lines: list[PricingLine] = []
    for row in items:
        qty, unit = _int(row.get("qty")), _int(row.get("unit_price_ngwee"))
        vendor = vendors.get(str(row["listing_id"]))
        if vendor is None or qty is None or unit is None or qty <= 0 or unit <= 0:
            continue
        lines.append(
            PricingLine(
                key=str(row["id"]),
                listing_id=str(row["listing_id"]),
                vendor_id=vendor,
                qty=qty,
                unit_price_ngwee=unit,
            )
        )
    for ticket in load_cart_ticket_lines(cart_id, client=client):
        if ticket.available and ticket.qty > 0 and ticket.unit_price_ngwee > 0:
            lines.append(
                PricingLine(
                    key=f"{TICKET_KEY_PREFIX}{ticket.id}",
                    listing_id=ticket.event_id,
                    vendor_id=ticket.vendor_id,
                    qty=ticket.qty,
                    unit_price_ngwee=ticket.unit_price_ngwee,
                    item_kind="event",
                )
            )
    return lines


def price_service_booking(
    client: Any,
    *,
    customer_id: str,
    service_id: str,
    vendor_id: str,
    booking_price_ngwee: int,
    offer_id: str,
) -> ServiceBookingPrice:
    """Allocated price of ``service_id`` in bundle ``offer_id`` against the customer's cart.

    Raises 409 AppErrors (``offers.*``) when the offer cannot price this booking;
    the caller then books nothing, so a customer never gets a half-applied bundle.
    """
    if not offers_enabled(client):
        raise _offer_error("offers.disabled", "Offers are not available yet", 404)
    offers = load_live_offer_rows(client, vendor_ids=[vendor_id], offer_ids=[offer_id])
    offer = offers[0] if offers else None
    if (
        offer is None
        or offer.vendor_id != vendor_id
        or offer.offer_type != "bundle"
        or not offer.cart_applicable
        or not any(i.item_kind == "service" and i.ref_id == service_id for i in offer.items)
    ):
        raise _offer_error("offers.not_available", "This offer is not available for this service")
    limit = per_customer_limits(client, [offer.id]).get(offer.id)
    if limit is not None:
        used = customer_offer_use_counts(client, customer_id=customer_id, offer_ids=[offer.id])
        if used.get(offer.id, 0) >= limit:
            raise _offer_error("offers.limit_reached", "You have already used this offer")
    rows = _customer_offer_item_rows(client, customer_id=customer_id, offer_ids=[offer.id])
    if pending_service_lines_from_rows(rows, require_paid=False):
        raise _offer_error(
            "offers.service_booking_pending",
            "Finish the bundle you already booked this service for first",
        )
    cart_lines = [line for line in _cart_basket(client, customer_id) if line.vendor_id == vendor_id]
    new_line = PricingLine(
        key=NEW_BOOKING_KEY,
        listing_id=service_id,
        vendor_id=vendor_id,
        qty=1,
        unit_price_ngwee=booking_price_ngwee,
        item_kind="service",
    )
    cap = max_discount_pct(client)
    priced = price_cart([*cart_lines, new_line], [offer], max_discount_pct=cap)
    application = priced.application_for(offer.id)
    if application is None or NEW_BOOKING_KEY not in application.line_keys:
        present = {(line.item_kind, line.listing_id) for line in cart_lines}
        missing = [
            i.ref_id
            for i in offer.items
            if i.item_kind != "service" and (i.item_kind, i.ref_id) not in present
        ]
        raise _offer_error(
            "offers.bundle_incomplete",
            "Add the other items of this bundle to your cart before booking the service",
            missing_ref_ids=missing,
        )
    outcome = priced.lines[NEW_BOOKING_KEY]
    if outcome.final_total_ngwee <= 0 or outcome.final_total_ngwee > booking_price_ngwee:
        raise _offer_error("offers.invalid_allocation", "Offer pricing produced an invalid line")
    snapshot = {
        **application.snapshot,
        "kind": "service",
        "service_id": service_id,
        "line_list_total_ngwee": outcome.list_total_ngwee,
        "line_final_total_ngwee": outcome.final_total_ngwee,
        "line_qty": 1,
    }
    return ServiceBookingPrice(
        offer_id=offer.id,
        service_id=service_id,
        list_total_ngwee=outcome.list_total_ngwee,
        final_total_ngwee=outcome.final_total_ngwee,
        snapshot=snapshot,
    )
