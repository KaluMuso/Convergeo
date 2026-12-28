"""Email the support team when a shopper reports a problem that needs a person.

One outbox email per admin who can handle support (``support.manage``), written in a
single statement. The email says what kind of problem it is, the short order reference
and the shopper's own words; it carries no phone number, no photo paths and no PIN
(support opens the order in the admin app for the rest).
"""

from __future__ import annotations

from typing import Final

from app.errors import AppError
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.stock.claim import sql_uuid

SUPPORT_REQUEST_TEMPLATE: Final = "admin_order_support_request"
SUPPORT_PERMISSIONS: Final = ("support.manage",)
# Buyer words are capped at 2000 on the way in; the room above that is for the item line.
MAX_DESCRIPTION_CHARS: Final = 2500


def support_request_alert_sql(
    *,
    request_id: str,
    order_id: str,
    order_reference: str,
    category_label: str,
    description: str,
    evidence_count: int,
) -> str:
    request_sql = sql_uuid(request_id, "request_id")
    preview = description[:MAX_DESCRIPTION_CHARS]
    if evidence_count > 0:
        preview += f" (photos attached: {int(evidence_count)})"
    order_sql = sql_uuid(order_id, "order_id")
    can_handle = " OR ".join(
        f"public.has_admin_permission(ur.user_id, {sql_literal(p)})" for p in SUPPORT_PERMISSIONS
    )
    return f"""
WITH ins AS (
  INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload, status)
  SELECT
    '{SUPPORT_REQUEST_TEMPLATE}:' || {request_sql}::text || ':' || a.user_id::text || ':email',
    'email',
    '{SUPPORT_REQUEST_TEMPLATE}',
    jsonb_build_object(
      'recipient_id', a.user_id,
      'order_id', {order_sql}::text,
      'order_reference', {sql_literal(order_reference)},
      'category', {sql_literal(category_label)},
      'description_preview', {sql_literal(preview)},
      'evidence_count', {int(evidence_count)}
    ),
    'pending'
  FROM (
    SELECT DISTINCT ur.user_id FROM public.user_roles ur
    WHERE (ur.role IN ('admin', 'superadmin') OR ur.role LIKE 'rbac\\_%') AND ({can_handle})
  ) AS a
  ON CONFLICT (dedupe_key) DO NOTHING
  RETURNING 1
)
SELECT (
  (SELECT count(*) FROM ins)
  + (SELECT count(*) FROM public.notification_outbox
     WHERE template = '{SUPPORT_REQUEST_TEMPLATE}'
       AND dedupe_key LIKE '{SUPPORT_REQUEST_TEMPLATE}:' || {request_sql}::text || ':%')
)::text;
"""


def queue_support_request(
    *,
    request_id: str,
    order_id: str,
    category_label: str,
    description: str,
    evidence_count: int,
) -> int:
    """Queue the emails; raises when nobody could be told, so the report is never lost."""
    result = run_sql_script(
        support_request_alert_sql(
            request_id=request_id,
            order_id=order_id,
            order_reference=order_id[:8].upper(),
            category_label=category_label,
            description=description,
            evidence_count=evidence_count,
        )
    )
    queued = int(result.rows[0]) if result.ok and result.rows else 0
    if queued < 1:
        raise AppError(
            code="support_unavailable",
            message="We could not pass your message to support. Please try again shortly",
            http_status=503,
            details={"message_key": "orders.report.errors.supportUnavailable"},
        )
    return queued
