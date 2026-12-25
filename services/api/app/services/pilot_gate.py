"""Pilot gate: services and events stay "coming soon" until their background jobs are on.

Feature flags (``feature_flags`` table, default OFF, seeded by
``supabase/migrations/20261129200000_pilot_services_events_flags.sql``) hold the
money-moving customer entry points of those mountains closed:

* ``services_live`` — everything customers do with services. On its own it opens posted
  jobs only: post a job, compare prices, accept one, pay.
* ``services_book_now``, ``services_free_requests``, ``services_direct_quotes`` — the other
  three ways in (book at a fixed price, ask for a free service, ask one provider for a
  price). Each needs ``services_live`` as well. Their rows are not seeded yet, so they read
  as OFF until a migration adds them.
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
SERVICES_BOOK_NOW_FLAG: Final = "services_book_now"
SERVICES_FREE_REQUESTS_FLAG: Final = "services_free_requests"
SERVICES_DIRECT_QUOTES_FLAG: Final = "services_direct_quotes"
EVENTS_LIVE_FLAG: Final = "events_live"


def services_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, SERVICES_LIVE_FLAG)


def events_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, EVENTS_LIVE_FLAG)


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


def service_way_open(service_client: ServiceRoleClient, flag: str) -> bool:
    """One of the extra ways to get a service. Off whenever services as a whole are off."""
    return services_live(service_client) and flag_enabled(service_client, flag)


def require_way_open(service_client: ServiceRoleClient, flag: str) -> None:
    """The way's own switch. Check ``services_live`` as well."""
    if not flag_enabled(service_client, flag):
        raise _coming_soon(
            flag,
            "common.servicesComingSoon",
            "This way of getting a service is not open yet. Post a job instead.",
        )


def require_service_way(service_client: ServiceRoleClient, flag: str) -> None:
    require_services_live(service_client)
    require_way_open(service_client, flag)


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
