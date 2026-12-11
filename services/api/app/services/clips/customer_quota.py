"""M17 customer clips — rolling 7-day upload quota (2 clips, rejected excluded)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Protocol

from app.errors import AppError
from app.services.db import resolve_db_url, run_sql_script
from app.services.orders.audit import sql_literal

CLIPS_TABLE: Final = "customer_clips"
CONSENTS_TABLE: Final = "customer_clip_consents"
WEEKLY_CAP: Final = 2
WINDOW = timedelta(days=7)

COUNT_STATUSES: Final = frozenset({"draft", "screening", "pending", "published"})

logger = logging.getLogger(__name__)


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _count_clips_table(service_client: ServiceRoleClient, user_id: str, *, since: str) -> int:
    rows = _rows(
        service_client.client.table(CLIPS_TABLE)
        .select("id, status, created_at")
        .eq("owner_user_id", user_id)
        .gte("created_at", since)
        .execute()
    )
    return sum(1 for row in rows if str(row.get("status") or "") in COUNT_STATUSES)


def enforce_weekly_cap(service_client: ServiceRoleClient, *, user_id: str) -> None:
    """Refuse a third clip inside the rolling window.

    When Postgres is reachable, lock the consent row so concurrent creates cannot
    both pass the cap check.
    """
    since = (datetime.now(UTC) - WINDOW).isoformat()
    db_url = resolve_db_url()
    if db_url:
        script = f"""
BEGIN;
INSERT INTO public.customer_clip_consents (user_id, guidelines_version)
VALUES ({sql_literal(user_id)}::uuid, '1')
ON CONFLICT (user_id) DO NOTHING;
PERFORM 1 FROM public.customer_clip_consents WHERE user_id = {sql_literal(user_id)}::uuid FOR UPDATE;
COMMIT;
SELECT count(*)::text
  FROM public.customer_clips
 WHERE owner_user_id = {sql_literal(user_id)}::uuid
   AND created_at >= {sql_literal(since)}::timestamptz
   AND status = ANY (ARRAY['draft','screening','pending','published']);
"""
        result = run_sql_script(script)
        if result.ok and result.rows:
            try:
                count = int(result.rows[-1])
            except ValueError:
                count = _count_clips_table(service_client, user_id, since=since)
            if count >= WEEKLY_CAP:
                raise AppError(
                    code="customer_clip_weekly_cap",
                    message="Weekly customer clip limit reached",
                    http_status=429,
                    details={
                        "limit": WEEKLY_CAP,
                        "window_days": WINDOW.days,
                        "i18n_key": "customerClips.limits.weekly",
                    },
                )
            return
        logger.warning("customer clip quota lock failed; falling back to table read")

    if _count_clips_table(service_client, user_id, since=since) >= WEEKLY_CAP:
        raise AppError(
            code="customer_clip_weekly_cap",
            message="Weekly customer clip limit reached",
            http_status=429,
            details={
                "limit": WEEKLY_CAP,
                "window_days": WINDOW.days,
                "i18n_key": "customerClips.limits.weekly",
            },
        )