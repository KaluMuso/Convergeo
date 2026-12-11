"""Checkout funnel event recorder and abandonment sweeper."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from app.services.analytics.flags import collect_v2_enabled
from app.services.analytics.writer import get_writer
from app.services.notifications.dedupe import build_dedupe_key
from app.services.notifications.fallback import channel_enabled
from app.services.notifications.marketing_urls import customer_marketing_urls
from app.services.stock.claim import run_sql_script, sql_uuid

logger = logging.getLogger(__name__)

FunnelStage = Literal[
    "cart_add",
    "checkout_start",
    "step_complete",
    "payment_start",
    "order_placed",
    "abandoned",
]

FUNNEL_STAGES: tuple[FunnelStage, ...] = (
    "cart_add",
    "checkout_start",
    "step_complete",
    "payment_start",
    "order_placed",
    "abandoned",
)

_ABANDONED_CHECKOUT_FLAG = "abandoned_cart"
_ABANDONED_OUTBOX_EVENT = "abandoned_cart"
_ABANDONED_OUTBOX_TEMPLATE = "abandoned_cart_recovery"
_ABANDONED_DELAY_KEY = "abandoned_checkout_delay_hours"
DEFAULT_ABANDONED_DELAY_HOURS = 3
_REMINDER_WINDOW_HOURS = 1
_OUTBOX_CHANNEL = "email"

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AbandonSweepResult:
    scanned: int
    abandoned: int
    notifications_enqueued: int


def _validate_uuid(value: str, field: str) -> None:
    if not _UUID_RE.match(value):
        raise ValueError(f"Invalid UUID for {field}")
    UUID(value)


def _sql_json(value: dict[str, Any]) -> str:
    payload = json.dumps(value, separators=(",", ":"), sort_keys=True)
    return "'" + payload.replace("'", "''") + "'::jsonb"


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _is_feature_flag_enabled(flag: str) -> bool:
    result = run_sql_script(
        f"""
SELECT coalesce(enabled, false)::text
FROM public.feature_flags
WHERE flag = {_sql_literal(flag)}
LIMIT 1;
"""
    )
    if not result.ok or not result.rows:
        return False
    return result.rows[0] in {"t", "true"}


def _load_customer_contact(customer_id: str) -> dict[str, str]:
    customer_sql = sql_uuid(customer_id, "customer_id")
    result = run_sql_script(
        f"""
SELECT coalesce(phone, ''), coalesce(locale, 'en'), coalesce(notif_prefs::text, '{{}}')
FROM public.profiles
WHERE id = {customer_sql};
"""
    )
    if not result.ok or not result.rows:
        return {}
    parts = result.rows[0].split("|")
    if len(parts) < 2:
        return {}
    prefs: dict[str, Any] = {}
    if len(parts) >= 3 and parts[2]:
        try:
            loaded = json.loads(parts[2])
            if isinstance(loaded, dict):
                prefs = loaded
        except ValueError:
            prefs = {}
    return {"phone": parts[0], "locale": parts[1], "notif_prefs": prefs}


def _enqueue_abandoned_checkout_sql(
    *,
    customer_id: str,
    payload: dict[str, Any],
) -> bool:
    dedupe_key = build_dedupe_key(_ABANDONED_OUTBOX_EVENT, customer_id, _OUTBOX_CHANNEL)
    result = run_sql_script(
        f"""
INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload, status)
VALUES (
  {_sql_literal(dedupe_key)},
  {_sql_literal(_OUTBOX_CHANNEL)},
  {_sql_literal(_ABANDONED_OUTBOX_TEMPLATE)},
  {_sql_json(payload)},
  'pending'
)
ON CONFLICT (dedupe_key) DO NOTHING
RETURNING id::text;
"""
    )
    if not result.ok:
        raise RuntimeError(f"enqueue abandoned_checkout failed: {result.error}")
    return bool(result.rows)


def build_record_event_sql(
    *,
    stage: FunnelStage,
    checkout_group_id: str | None,
    snapshot: dict[str, Any],
    customer_id: str | None = None,
) -> str:
    """The idempotent funnel INSERT (validated inputs only; raises ValueError)."""
    if checkout_group_id is not None:
        _validate_uuid(checkout_group_id, "checkout_group_id")
    if customer_id is not None:
        _validate_uuid(customer_id, "customer_id")

    group_sql = (
        "null" if checkout_group_id is None else sql_uuid(checkout_group_id, "checkout_group_id")
    )
    customer_sql = "null" if customer_id is None else sql_uuid(customer_id, "customer_id")
    snapshot_sql = _sql_json(snapshot)

    if checkout_group_id is None:
        return f"""
INSERT INTO public.funnel_events (stage, checkout_group_id, customer_id, snapshot)
VALUES ('{stage}', null, {customer_sql}, {snapshot_sql})
RETURNING id::text, stage, created_at::text;
"""
    return f"""
INSERT INTO public.funnel_events (stage, checkout_group_id, customer_id, snapshot)
VALUES ('{stage}', {group_sql}, {customer_sql}, {snapshot_sql})
ON CONFLICT (checkout_group_id, stage) WHERE checkout_group_id IS NOT NULL
DO NOTHING
RETURNING id::text, stage, created_at::text;
"""


def record_event(
    *,
    stage: FunnelStage,
    checkout_group_id: str | None,
    snapshot: dict[str, Any],
    customer_id: str | None = None,
) -> dict[str, Any] | None:
    """Insert a funnel row; idempotent per (checkout_group_id, stage).

    Returns the inserted row, or None when the stage was already recorded.
    """
    insert_sql = build_record_event_sql(
        stage=stage,
        checkout_group_id=checkout_group_id,
        snapshot=snapshot,
        customer_id=customer_id,
    )
    result = run_sql_script(insert_sql)
    if not result.ok:
        raise RuntimeError(f"funnel record_event failed: {result.error}")
    if not result.rows:
        return None
    parts = result.rows[0].split("|")
    if len(parts) < 3:
        return None
    return {"id": parts[0], "stage": parts[1], "created_at": parts[2]}


def record_event_best_effort(
    *,
    stage: FunnelStage,
    checkout_group_id: str | None,
    snapshot: dict[str, Any],
    customer_id: str | None = None,
) -> dict[str, Any] | None:
    """Fire-and-forget ``record_event``: swallow every error so a funnel emit on a
    live request path (cart/checkout/payment/order) can never break that request.

    Returns the inserted row, or ``None`` when the stage was already recorded OR the
    write failed. Server operational analytics — written regardless of consent.

    analytics_v2 (1A-05): when ``analytics_v2_collect`` is ON the same idempotent SQL is
    handed to the bounded per-worker analytics writer instead of running inline, so the
    INSERT never blocks the async request's event loop or competes for the request's
    pool connection; the return value is then always ``None`` (no caller uses it).
    """
    try:
        if collect_v2_enabled():
            script = build_record_event_sql(
                stage=stage,
                checkout_group_id=checkout_group_id,
                snapshot=snapshot,
                customer_id=customer_id,
            )
            get_writer().submit_sql(script, kind=f"funnel_{stage}")
            return None
        return record_event(
            stage=stage,
            checkout_group_id=checkout_group_id,
            snapshot=snapshot,
            customer_id=customer_id,
        )
    except Exception:  # noqa: BLE001 — analytics must never break the caller.
        logger.debug("funnel emit swallowed for stage=%s", stage, exc_info=True)
        return None


def _fetch_abandon_candidates() -> list[str]:
    """Checkout groups with expired reservations and no order_placed or prior abandoned event."""
    result = run_sql_script(
        """
SELECT DISTINCT sr.checkout_group_id::text
FROM public.stock_reservations sr
WHERE sr.expires_at < timezone('utc', now())
  AND sr.expires_at > timezone('utc', now()) - interval '48 hours'
  AND NOT EXISTS (
    SELECT 1 FROM public.funnel_events fe
    WHERE fe.checkout_group_id = sr.checkout_group_id
      AND fe.stage = 'order_placed'
  )
  AND NOT EXISTS (
    SELECT 1 FROM public.funnel_events fe
    WHERE fe.checkout_group_id = sr.checkout_group_id
      AND fe.stage = 'abandoned'
  )
  AND NOT EXISTS (
    SELECT 1 FROM public.orders o
    WHERE o.checkout_group_id = sr.checkout_group_id
  );
"""
    )
    if not result.ok:
        raise RuntimeError(f"fetch abandon candidates failed: {result.error}")
    return [row for row in result.rows if row]


def _build_cart_snapshot(checkout_group_id: str) -> dict[str, Any]:
    group_sql = sql_uuid(checkout_group_id, "checkout_group_id")
    group_result = run_sql_script(
        f"""
SELECT
  cg.id::text,
  cg.customer_id::text,
  cg.status,
  cg.subtotal_ngwee::text,
  cg.delivery_fee_ngwee::text,
  cg.total_ngwee::text
FROM public.checkout_groups cg
WHERE cg.id = {group_sql};
"""
    )
    if not group_result.ok or not group_result.rows:
        return {"checkout_group_id": checkout_group_id, "lines": []}

    parts = group_result.rows[0].split("|")
    snapshot: dict[str, Any] = {
        "checkout_group_id": parts[0] if len(parts) > 0 else checkout_group_id,
        "customer_id": parts[1] if len(parts) > 1 else None,
        "status": parts[2] if len(parts) > 2 else "pending",
        "subtotal_ngwee": int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0,
        "delivery_fee_ngwee": int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0,
        "total_ngwee": int(parts[5]) if len(parts) > 5 and parts[5].isdigit() else 0,
        "lines": [],
    }

    lines_result = run_sql_script(
        f"""
SELECT listing_id::text, qty::text
FROM public.stock_reservations
WHERE checkout_group_id = {group_sql};
"""
    )
    if lines_result.ok:
        for row in lines_result.rows:
            line_parts = row.split("|")
            if len(line_parts) == 2:
                snapshot["lines"].append({"listing_id": line_parts[0], "qty": int(line_parts[1])})
    return snapshot


def _maybe_enqueue_abandoned_checkout(
    *,
    checkout_group_id: str,
    snapshot: dict[str, Any],
) -> bool:
    if not _is_feature_flag_enabled(_ABANDONED_CHECKOUT_FLAG):
        return False

    customer_id = snapshot.get("customer_id")
    if not isinstance(customer_id, str) or not customer_id:
        return False

    contact = _load_customer_contact(customer_id)
    notif_prefs = contact.get("notif_prefs")
    prefs = notif_prefs if isinstance(notif_prefs, dict) else {}
    if not channel_enabled("email", prefs):
        return False

    # Phone is optional on the payload; delivery is email-only for this nudge.
    raw_phone = contact.get("phone")
    phone = raw_phone.strip() if isinstance(raw_phone, str) else ""
    locale = str(contact.get("locale", "en"))

    payload: dict[str, Any] = {
        "checkout_group_id": checkout_group_id,
        "cart_id": checkout_group_id,
        "recipient_id": customer_id,
        "phone_e164": phone,
        "locale": locale,
        "abandoned_at": datetime.now(UTC).isoformat(),
        **customer_marketing_urls(locale=locale),
    }
    return _enqueue_abandoned_checkout_sql(
        customer_id=customer_id,
        payload=payload,
    )


def _abandoned_outbox_guard_sql() -> str:
    """One recovery reminder per customer (any checkout); skip already-queued rows."""
    return """
  AND NOT EXISTS (
    SELECT 1 FROM public.notification_outbox no
    WHERE no.dedupe_key LIKE 'abandoned_cart:' || fe.customer_id::text || ':%'
  )
"""


def _abandoned_due_candidates_sql(*, delay: int, window: int) -> str:
    return f"""
SELECT fe.checkout_group_id::text, fe.snapshot::text
FROM public.funnel_events fe
WHERE fe.stage = 'abandoned'
  AND fe.checkout_group_id IS NOT NULL
  AND fe.customer_id IS NOT NULL
  AND fe.created_at <= timezone('utc', now()) - make_interval(hours => {int(delay)})
  AND fe.created_at > timezone('utc', now()) - make_interval(hours => {int(delay) + int(window)})
  AND NOT EXISTS (
    SELECT 1 FROM public.orders o WHERE o.checkout_group_id = fe.checkout_group_id
  )
{_abandoned_outbox_guard_sql()}
ORDER BY fe.created_at
LIMIT 200;
"""


def _abandoned_delay_hours() -> int:
    """Hours to wait after abandonment before emailing (platform_config, default 3)."""
    result = run_sql_script(
        f"""
SELECT (value #>> '{{}}')
FROM public.platform_config
WHERE key = {_sql_literal(_ABANDONED_DELAY_KEY)}
LIMIT 1;
"""
    )
    if result.ok and result.rows and result.rows[0].strip().isdigit():
        return min(int(result.rows[0].strip()), 168)
    return DEFAULT_ABANDONED_DELAY_HOURS


def list_abandoned_recovery_candidates() -> list[dict[str, Any]]:
    """Due abandoned checkouts for n8n preview/tick (no outbox writes)."""
    if not _is_feature_flag_enabled(_ABANDONED_CHECKOUT_FLAG):
        return []
    delay = _abandoned_delay_hours()
    window = _REMINDER_WINDOW_HOURS
    result = run_sql_script(_abandoned_due_candidates_sql(delay=delay, window=window))
    if not result.ok:
        raise RuntimeError(f"fetch due abandoned notifications failed: {result.error}")
    items: list[dict[str, Any]] = []
    seen_customers: set[str] = set()
    for row in result.rows:
        group_id, _, snapshot_text = row.partition("|")
        try:
            snapshot = json.loads(snapshot_text)
        except ValueError:
            continue
        if not isinstance(snapshot, dict):
            continue
        customer_id = snapshot.get("customer_id")
        if not isinstance(customer_id, str) or not customer_id:
            continue
        if customer_id in seen_customers:
            continue
        contact = _load_customer_contact(customer_id)
        notif_prefs = contact.get("notif_prefs")
        prefs = notif_prefs if isinstance(notif_prefs, dict) else {}
        if not channel_enabled("email", prefs):
            continue
        seen_customers.add(customer_id)
        locale = str(contact.get("locale", "en"))
        phone = contact.get("phone")
        phone = phone.strip() if isinstance(phone, str) else ""
        items.append(
            {
                "cart_id": group_id,
                "checkout_group_id": group_id,
                "dedupe_entity": customer_id,
                "recipient_id": customer_id,
                "phone_e164": phone,
                "locale": locale,
                "abandoned_at": datetime.now(UTC).isoformat(),
                **customer_marketing_urls(locale=locale),
            }
        )
    return items


def enqueue_due_abandoned_notifications() -> int:
    """Enqueue one recovery email per checkout, ``delay`` to ``delay + 1`` hours after abandon.

    Analytics recording (``sweep_abandoned``) stays immediate; only the customer
    notification waits. The narrow window plus outbox dedupe guarantees a single mail.
    """
    if not _is_feature_flag_enabled(_ABANDONED_CHECKOUT_FLAG):
        return 0
    delay = _abandoned_delay_hours()
    window = _REMINDER_WINDOW_HOURS
    result = run_sql_script(_abandoned_due_candidates_sql(delay=delay, window=window))
    if not result.ok:
        raise RuntimeError(f"fetch due abandoned notifications failed: {result.error}")
    enqueued = 0
    seen_customers: set[str] = set()
    for row in result.rows:
        group_id, _, snapshot_text = row.partition("|")
        try:
            snapshot = json.loads(snapshot_text)
        except ValueError:
            continue
        if not isinstance(snapshot, dict):
            continue
        customer_id = snapshot.get("customer_id")
        if not isinstance(customer_id, str) or not customer_id or customer_id in seen_customers:
            continue
        if _maybe_enqueue_abandoned_checkout(checkout_group_id=group_id, snapshot=snapshot):
            seen_customers.add(customer_id)
            enqueued += 1
    return enqueued


def sweep_abandoned(now: datetime | None = None) -> AbandonSweepResult:
    """Detect checkout abandonment on reservation expiry; optionally enqueue recovery outbox."""
    _ = now  # reserved for deterministic tests; queries use DB clock
    candidates = _fetch_abandon_candidates()
    abandoned = 0

    for checkout_group_id in candidates:
        snapshot = _build_cart_snapshot(checkout_group_id)
        recorded = record_event(
            stage="abandoned",
            checkout_group_id=checkout_group_id,
            snapshot=snapshot,
            customer_id=snapshot.get("customer_id")
            if isinstance(snapshot.get("customer_id"), str)
            else None,
        )
        if recorded is None:
            continue
        abandoned += 1

    # Notifications wait for the configured delay (default 3h); see the function above.
    notifications_enqueued = enqueue_due_abandoned_notifications()

    return AbandonSweepResult(
        scanned=len(candidates),
        abandoned=abandoned,
        notifications_enqueued=notifications_enqueued,
    )
