"""Pilot gate: services and events stay "coming soon" until their background jobs are on.

Two feature flags (``feature_flags`` table, default OFF, seeded by
``supabase/migrations/20261129200000_pilot_services_events_flags.sql``) hold the
money-moving customer entry points of those mountains closed:

* ``services_live`` — booking a service, requesting a free service, posting a job, and
  sending a service RFQ.
* ``events_live`` — adding event tickets to the cart and checking out a cart that holds
  tickets.

Why: service auto-confirm / RFQ expiry and event escrow release / refund jobs are not
running in production yet, so a paid service deposit or ticket could never settle.

Posture (same as coupons / clips): **fail closed**. A missing row or an unreadable table
means OFF. Read fresh on every call, so flipping the flag in admin (Config -> Feature
flags) takes effect on the next request with no deploy.

The gate covers *new* customer commitments only. Existing orders, tickets, bookings,
vendor and admin tooling keep working.
"""

from __future__ import annotations

from typing import Final

from app.errors import AppError
from app.services.coupons.store import ServiceRoleClient, flag_enabled

SERVICES_LIVE_FLAG: Final = "services_live"
EVENTS_LIVE_FLAG: Final = "events_live"
#: New cash on delivery orders. Orders already placed are never affected.
CASH_ON_DELIVERY_FLAG: Final = "cash_on_delivery"


def services_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, SERVICES_LIVE_FLAG)


def events_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, EVENTS_LIVE_FLAG)


def cash_on_delivery_on(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, CASH_ON_DELIVERY_FLAG)


def require_cash_on_delivery(service_client: ServiceRoleClient) -> None:
    """Refuse a NEW cash on delivery order while the switch is off, missing or unreadable."""
    if not cash_on_delivery_on(service_client):
        raise AppError(
            code="checkout.cod_unavailable",
            message="Cash on delivery isn't available right now. Pay with Mobile Money or card.",
            http_status=409,
            details={
                "flag": CASH_ON_DELIVERY_FLAG,
                "message_key": "checkout.payment.codUnavailable",
                "field": "method",
            },
        )


def _coming_soon(flag: str, message_key: str, message: str) -> AppError:
    return AppError(
        code="pilot.coming_soon",
        message=message,
        http_status=403,
        details={"flag": flag, "message_key": message_key},
    )


def require_services_live(service_client: ServiceRoleClient) -> None:
    if not services_live(service_client):
        raise _coming_soon(
            SERVICES_LIVE_FLAG,
            "common.servicesComingSoon",
            "Services are coming soon and cannot be booked yet",
        )


def require_events_live(service_client: ServiceRoleClient) -> None:
    if not events_live(service_client):
        raise _coming_soon(
            EVENTS_LIVE_FLAG,
            "common.eventsComingSoon",
            "Events are coming soon and tickets cannot be bought yet",
        )


def checkout_group_has_tickets(service_client: ServiceRoleClient, checkout_group_id: str) -> bool:
    """True when the group holds event tickets, in either shape a ticket checkout takes.

    * unified cart: a row in ``checkout_ticket_holds``;
    * direct ``/tickets/checkout`` or RSVP: ``orders`` of the group carrying an
      ``order_items`` row with ``item_kind = 'ticket'`` (no hold row is written).
    """
    client = service_client.client
    holds = (
        client.table("checkout_ticket_holds")
        .select("id")
        .eq("checkout_group_id", checkout_group_id)
        .limit(1)
        .execute()
    )
    data = getattr(holds, "data", None)
    if isinstance(data, list) and len(data) > 0:
        return True
    orders = (
        client.table("orders").select("id").eq("checkout_group_id", checkout_group_id).execute()
    )
    rows = getattr(orders, "data", None)
    order_ids = (
        [r["id"] for r in rows if isinstance(r, dict) and "id" in r]
        if isinstance(rows, list)
        else []
    )
    if not order_ids:
        return False
    items = (
        client.table("order_items")
        .select("id")
        .in_("order_id", order_ids)
        .eq("item_kind", "ticket")
        .limit(1)
        .execute()
    )
    item_rows = getattr(items, "data", None)
    return isinstance(item_rows, list) and len(item_rows) > 0


def require_events_live_for_group(
    service_client: ServiceRoleClient, checkout_group_id: str
) -> None:
    """Block starting payment for a checkout that holds tickets while events are not live.

    Covers tickets created before the entry-point gates or while the flag was on.
    """
    if checkout_group_has_tickets(service_client, checkout_group_id):
        require_events_live(service_client)
