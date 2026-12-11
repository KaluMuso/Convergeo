"""Vertical experience flags (default OFF, fail closed via ``flag_enabled``).

Seeded by ``supabase/migrations/20261211120000_vertical_flags.sql``. ``services_live`` and
``events_live`` remain in ``pilot_gate``; this module holds the V7 vertical rollout flags
read by the storefront config surface and future vertical gates.
"""

from __future__ import annotations

from typing import Final

from app.services.coupons.store import ServiceRoleClient, flag_enabled

VERTICAL_SHELL_V2_FLAG: Final = "vertical_shell_v2"
BOOKING_SLOTS_LIVE_FLAG: Final = "booking_slots_live"
CLASSIFIEDS_LIVE_FLAG: Final = "classifieds_live"
SUPPLIES_CALCULATOR_FLAG: Final = "supplies_calculator"


def vertical_shell_v2(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, VERTICAL_SHELL_V2_FLAG)


def booking_slots_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, BOOKING_SLOTS_LIVE_FLAG)


def classifieds_live(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, CLASSIFIEDS_LIVE_FLAG)


def supplies_calculator(service_client: ServiceRoleClient) -> bool:
    return flag_enabled(service_client, SUPPLIES_CALCULATOR_FLAG)