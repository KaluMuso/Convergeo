"""Messages about posted, booked and free jobs: who hears what, as outbox rows.

A step writes its row in its own transaction (``notice_sql``), so a step that happened tells the
other side, once. The exception is the customer's confirmation: that row follows the money step,
so a failed message can never undo a release.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from app.services.notifications.dedupe import build_dedupe_key
from app.services.orders.audit import sql_literal

PRICE_RECEIVED_TEMPLATE = "service_price_received"
PRICE_NOT_CHOSEN_TEMPLATE = "service_price_not_chosen"
JOB_DONE_TEMPLATE = "service_job_done"
JOB_CONFIRMED_TEMPLATE = "service_job_confirmed"
FREE_REQUESTED_TEMPLATE = "free_booking_requested"
FREE_ACCEPTED_TEMPLATE = "free_booking_accepted"
FREE_DECLINED_TEMPLATE = "free_booking_declined"
FREE_CANCELLED_TEMPLATE = "free_booking_cancelled"

CHANNEL = "whatsapp"


def notice_sql(
    template: str, *, entity_id: str, payload: Mapping[str, Any], only_if: str = "true"
) -> str:
    """One queued message; a repeat of the same step adds nothing."""
    return f"""
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload)
SELECT {sql_literal(build_dedupe_key(template, entity_id, CHANNEL))}, '{CHANNEL}',
  {sql_literal(template)}, {sql_literal(json.dumps(dict(payload), sort_keys=True))}::jsonb
WHERE {only_if}
ON CONFLICT (dedupe_key) DO NOTHING;
"""


def close_other_prices_sql(*, job_sql: str, chosen_quote_sql: str) -> str:
    """Decline the live prices the customer did not choose and tell those providers."""
    return f"""
WITH closed AS (
  UPDATE public.job_quotes SET status = 'declined'
  WHERE job_id = {job_sql} AND id <> {chosen_quote_sql} AND status = 'submitted'
    AND (expires_at IS NULL OR expires_at > clock_timestamp())
  RETURNING id, job_id, provider_vendor_id
)
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload)
SELECT '{PRICE_NOT_CHOSEN_TEMPLATE}:' || closed.id || ':{CHANNEL}', '{CHANNEL}',
  '{PRICE_NOT_CHOSEN_TEMPLATE}',
  jsonb_build_object('job_id', closed.job_id, 'vendor_id', closed.provider_vendor_id,
    'recipient_id', v.owner_user_id)
FROM closed JOIN public.vendors v ON v.id = closed.provider_vendor_id
WHERE v.owner_user_id IS NOT NULL
ON CONFLICT (dedupe_key) DO NOTHING;
"""


_FREE_STEP_TEMPLATES = {
    "accepted": FREE_ACCEPTED_TEMPLATE,
    "declined": FREE_DECLINED_TEMPLATE,
    "cancelled": FREE_CANCELLED_TEMPLATE,
}


def free_booking_step_notice_sql(booking_sql: str, to: str) -> str:
    """The provider's answer goes to the customer; a customer's cancellation to the provider."""
    template = _FREE_STEP_TEMPLATES.get(to)
    if template is None:
        return ""
    recipient = "v.owner_user_id" if to == "cancelled" else "b.customer_id"
    return f"""
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload)
SELECT '{template}:' || b.id || ':{CHANNEL}', '{CHANNEL}', '{template}',
  jsonb_build_object('booking_id', b.id, 'vendor_id', b.vendor_id,
    'provider_name', v.display_name, 'recipient_id', {recipient})
FROM public.service_free_bookings b JOIN public.vendors v ON v.id = b.vendor_id
WHERE b.id = {booking_sql} AND {recipient} IS NOT NULL
ON CONFLICT (dedupe_key) DO NOTHING;
"""
