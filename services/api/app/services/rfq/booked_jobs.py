"""Jobs a customer has agreed with a provider: where each one stands.

Read-only. ``stage`` is worked out from the money and the audit trail, because the job row
itself stays ``accepted`` from the moment a price is accepted until the customer confirms.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from app.services.moderation.private_text import public_shop_name
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.stock.claim import sql_uuid

BookedJobStage = Literal["unpaid", "to_do", "to_confirm", "completed"]
PROVIDER_COMPLETE_ACTION = "job.provider_completed"
MAX_BOOKED_JOBS = 200


@dataclass(frozen=True, slots=True)
class BookedJob:
    id: str
    order_id: str
    vendor_id: str
    vendor_name: str
    category: str
    description: str
    preferred_date: str | None
    service_area: str
    total_ngwee: int
    stage: BookedJobStage
    #: When the job entered this stage.
    since: str


def _parse(raw: str) -> BookedJob:
    row: dict[str, Any] = json.loads(raw)
    return BookedJob(**{**row, "vendor_name": public_shop_name(row["vendor_name"])})


def list_booked_jobs(
    *,
    vendor_id: str | None = None,
    job_id: str | None = None,
    include_completed: bool = False,
    limit: int = MAX_BOOKED_JOBS,
) -> list[BookedJob]:
    """Agreed jobs, longest in their stage first; one shop's when ``vendor_id`` is given."""
    statuses = ("accepted", "completed") if include_completed else ("accepted",)
    vendor_sql = (
        f"AND o.vendor_id = {sql_uuid(vendor_id, 'vendor_id')}" if vendor_id is not None else ""
    )
    job_sql = f"AND j.id = {sql_uuid(job_id, 'job_id')}" if job_id is not None else ""
    result = run_sql_script(
        f"""
WITH booked AS (
  SELECT DISTINCT ON (j.id)
    j.id, j.status, j.category, j.description, j.preferred_date,
    o.id AS order_id, o.created_at AS booked_at, o.updated_at AS order_updated_at,
    v.id AS vendor_id, v.display_name AS vendor_name, q.amount_ngwee,
    (SELECT min(p.updated_at) FROM public.payments p
      WHERE p.checkout_group_id = o.checkout_group_id AND p.status = 'success') AS paid_at,
    (SELECT min(a.at) FROM public.audit_log a
      WHERE a.entity_type = 'job' AND a.entity_id = j.id
        AND a.action = {sql_literal(PROVIDER_COMPLETE_ACTION)}) AS done_at,
    coalesce((SELECT a.after ->> 'service_area' FROM public.audit_log a
      WHERE a.entity_type = 'job' AND a.entity_id = j.id AND a.action = 'job.created'
      ORDER BY a.at LIMIT 1), '') AS service_area
  FROM public.jobs j
  JOIN public.order_item_services ois ON ois.job_id = j.id
  JOIN public.order_items oi ON oi.id = ois.order_item_id AND oi.item_kind = 'service_deposit'
  JOIN public.orders o ON o.id = oi.order_id AND o.status <> 'cancelled'
  JOIN public.job_quotes q ON q.id = ois.quote_id
  JOIN public.vendors v ON v.id = o.vendor_id
  WHERE j.status IN ({", ".join(sql_literal(status) for status in statuses)})
    {vendor_sql} {job_sql}
  ORDER BY j.id, o.created_at DESC
), staged AS (
  SELECT *,
    CASE
      WHEN status = 'completed' THEN 'completed'
      WHEN paid_at IS NULL THEN 'unpaid'
      WHEN done_at IS NULL THEN 'to_do'
      ELSE 'to_confirm'
    END AS stage
  FROM booked
), timed AS (
  SELECT *,
    CASE stage
      WHEN 'completed' THEN order_updated_at
      WHEN 'unpaid' THEN booked_at
      WHEN 'to_do' THEN paid_at
      ELSE greatest(done_at, paid_at)
    END AS since
  FROM staged
)
SELECT json_build_object(
  'id', id, 'order_id', order_id, 'vendor_id', vendor_id, 'vendor_name', vendor_name,
  'category', category, 'description', description, 'preferred_date', preferred_date,
  'service_area', service_area, 'total_ngwee', amount_ngwee, 'stage', stage,
  'since', since)::text
FROM timed
ORDER BY (stage = 'completed'), since
LIMIT {int(limit)};
"""
    )
    if not result.ok:
        raise RuntimeError(f"booked jobs lookup failed: {result.error}")
    return [_parse(row) for row in result.rows]
