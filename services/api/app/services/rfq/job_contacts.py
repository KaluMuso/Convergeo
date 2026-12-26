"""Phone numbers and the address of one paid service job.

King's rule (25 Dec 2026): the customer and the provider see each other's phone number, and the
provider sees the address, only after payment and only for that job. Every answer that carries
one of these goes through :func:`read_job_contacts`, which checks the payment itself. They are
hidden again once the job is confirmed or cancelled.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from app.services.orders.audit import run_sql_script, sql_literal
from app.services.stock.claim import sql_uuid

ADDRESS_SET_ACTION = "job.address_set"
AddressResult = Literal["saved", "no_address", "no_job"]


@dataclass(frozen=True, slots=True)
class JobAddress:
    landmark: str
    area: str | None
    lat: float | None
    lng: float | None


@dataclass(frozen=True, slots=True)
class JobContacts:
    customer_phone: str | None
    provider_phone: str | None
    address: JobAddress | None


def _dialable(phone: str | None) -> str | None:
    """Shops store ``260…`` and customers ``+260…``; a phone needs the plus to dial."""
    return f"+{phone}" if phone and phone.startswith("260") else phone


def _parse(raw: str) -> JobContacts:
    row: dict[str, Any] = json.loads(raw)
    address = row["address"]
    return JobContacts(
        customer_phone=_dialable(row["customer_phone"]),
        provider_phone=_dialable(row["provider_phone"]),
        address=JobAddress(**address) if address else None,
    )


#: The open order of a job, before the customer confirms it or it is cancelled.
_OPEN_ORDER_FROM = """
  FROM public.jobs j
  JOIN public.order_item_services ois ON ois.job_id = j.id
  JOIN public.order_items oi ON oi.id = ois.order_item_id AND oi.item_kind = 'service_deposit'
  JOIN public.orders o ON o.id = oi.order_id AND o.status NOT IN ('cancelled', 'completed')
"""


def read_job_contacts(job_id: str) -> JobContacts | None:
    """Both sides' details, or ``None`` unless the job is paid for and still running.

    The caller has already checked who is asking, and shows each side only the other's details.
    """
    result = run_sql_script(
        f"""
SELECT json_build_object(
  'customer_phone', coalesce(nullif(trim(a.phone), ''), nullif(trim(cg.contact_phone), ''),
                             nullif(trim(p.phone), '')),
  'provider_phone', coalesce(nullif(trim(v.contact_phone), ''),
                             nullif(trim(v.whatsapp_msisdn), '')),
  'address', CASE WHEN a.id IS NULL THEN NULL ELSE json_build_object(
    'landmark', a.landmark, 'area', ar.name, 'lat', a.lat, 'lng', a.lng) END)::text
{_OPEN_ORDER_FROM}
  JOIN public.checkout_groups cg ON cg.id = o.checkout_group_id
  JOIN public.vendors v ON v.id = o.vendor_id
  LEFT JOIN public.profiles p ON p.id = j.customer_id
  LEFT JOIN public.addresses a ON a.id = o.address_id AND a.user_id = j.customer_id
  LEFT JOIN public.areas ar ON ar.slug = a.area_slug
WHERE j.id = {sql_uuid(job_id, "job_id")} AND j.status = 'accepted'
  AND EXISTS (SELECT 1 FROM public.payments pay
    WHERE pay.checkout_group_id = o.checkout_group_id AND pay.status = 'success')
ORDER BY o.created_at DESC
LIMIT 1;
"""
    )
    if not result.ok:
        raise RuntimeError(f"job contacts lookup failed: {result.error}")
    return _parse(result.rows[0]) if result.rows else None


def set_job_address(*, job_id: str, customer_id: str, address_id: str) -> AddressResult:
    """Point the job's open order at one of the customer's own saved addresses."""
    job, customer = sql_uuid(job_id, "job_id"), sql_uuid(customer_id, "customer_id")
    result = run_sql_script(
        f"""
WITH target AS (
  SELECT o.id {_OPEN_ORDER_FROM}
  WHERE j.id = {job} AND j.customer_id = {customer} AND j.status = 'accepted'
  FOR UPDATE OF o
), chosen AS (
  SELECT id FROM public.addresses
  WHERE id = {sql_uuid(address_id, "address_id")} AND user_id = {customer}
), saved AS (
  UPDATE public.orders o SET address_id = chosen.id
  FROM target, chosen WHERE o.id = target.id
  RETURNING o.id, chosen.id AS address_id
), logged AS (
  INSERT INTO public.audit_log (actor, action, entity_type, entity_id, after)
  SELECT {customer}, {sql_literal(ADDRESS_SET_ACTION)}, 'job', {job},
    jsonb_build_object('address_id', address_id) FROM saved
)
SELECT CASE WHEN EXISTS (SELECT 1 FROM saved) THEN 'saved'
  WHEN EXISTS (SELECT 1 FROM target) THEN 'no_address' ELSE 'no_job' END;
"""
    )
    if not result.ok or not result.rows:
        raise RuntimeError(f"job address update failed: {result.error}")
    outcome = result.rows[0]
    return "saved" if outcome == "saved" else "no_address" if outcome == "no_address" else "no_job"
