"""Pilot gate: services and events stay "coming soon" until their background jobs are on.

Feature flags (``feature_flags`` table, default OFF, seeded by
``supabase/migrations/20261129200000_pilot_services_events_flags.sql`` and
``20261226120000_event_opening_controls.sql``) hold the customer entry points of
those mountains closed:

* ``services_live`` — booking a service, requesting a free service, posting a job, and
  sending a service RFQ.
* ``events_live`` — the events pages, and reserving free tickets.
* ``event_paid_tickets_live`` — on top of ``events_live``: buying tickets (cart tickets,
  ticket checkout, and starting payment for either). Free tickets can open first.
* ``event_ticket_sending_live`` — sending a ticket to a friend. The friend claims it with
  a confirmed phone number, so it waits until numbers can be confirmed.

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
PAID_TICKETS_LIVE_FLAG: Final = "event_paid_tickets_live"
TICKET_SENDING_LIVE_FLAG: Final = "event_ticket_sending_live"


def services_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, SERVICES_LIVE_FLAG)


def events_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, EVENTS_LIVE_FLAG)


def paid_tickets_live(service_client: ServiceRoleClient) -> bool:
    return events_live(service_client) and flag_enabled(service_client, PAID_TICKETS_LIVE_FLAG)


def ticket_sending_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, TICKET_SENDING_LIVE_FLAG)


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
            "Events are coming soon and tickets cannot be booked yet",
        )


def require_paid_tickets_live(service_client: ServiceRoleClient) -> None:
    """Every way to pay for a ticket. Free tickets need only ``require_events_live``."""
    require_events_live(service_client)
    if not paid_tickets_live(service_client):
        raise _coming_soon(
            PAID_TICKETS_LIVE_FLAG,
            "common.paidTicketsComingSoon",
            "Paid tickets are coming soon and cannot be bought yet",
        )


def require_ticket_sending_live(service_client: ServiceRoleClient) -> None:
    if not ticket_sending_live(service_client):
        raise _coming_soon(
            TICKET_SENDING_LIVE_FLAG,
            "events.transfer.errors.comingSoon",
            "Sending a ticket to a friend is coming soon",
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


def require_paid_tickets_live_for_group(
    service_client: ServiceRoleClient, checkout_group_id: str
) -> None:
    """Block starting payment for a checkout that holds tickets while they are not on sale.

    Covers tickets created before the entry-point gates or while the flag was on.
    """
    if checkout_group_has_tickets(service_client, checkout_group_id):
        require_paid_tickets_live(service_client)
