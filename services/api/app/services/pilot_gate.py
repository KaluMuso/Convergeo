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


def require_events_live(service_client: ServiceRoleClient) -> None:
    if not events_live(service_client):
        raise _coming_soon(
            EVENTS_LIVE_FLAG,
            "common.eventsComingSoon",
            "Events are coming soon and tickets cannot be bought yet",
        )
