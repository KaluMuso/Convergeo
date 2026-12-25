"""Read-only admin board: cancelled paid orders whose money has not gone back yet.

We promise buyers their money back within 24 hours when a shop cancels a paid order. Refunds
are made by hand in the pilot, so staff need one list that shows every cancelled paid order
still waiting, with the time left. This board moves no money and changes no state.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.db import run_sql_script
from fastapi import APIRouter
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

REFUND_PROMISE_HOURS = 24
ROW_LIMIT = 200

# Cancelled, not cash on delivery, money collected, no completed refund. An order already
# released to the shop is still listed (flagged), because a hidden refund is worse. Refund ledger
# rows are written when a refund is decided, not when the buyer is paid, so only a completed
# refund takes an order off the list.
_OWED_SQL = f"""
SELECT coalesce(json_agg(r ORDER BY r.due_at), '[]'::json)::text FROM (
  SELECT o.id AS order_id,
         v.display_name AS vendor_name,
         c.cancelled_at,
         c.cancelled_at + interval '{REFUND_PROMISE_HOURS} hours' AS due_at,
         EXISTS (SELECT 1 FROM public.refunds rf
                 WHERE rf.order_id = o.id AND rf.status NOT IN ('completed', 'failed'))
           AS refund_started,
         EXISTS (SELECT 1 FROM public.ledger_transactions lt
                 WHERE lt.order_id = o.id AND lt.kind = 'release_to_vendor')
           AS released_to_shop
  FROM public.orders o
  JOIN public.vendors v ON v.id = o.vendor_id
  CROSS JOIN LATERAL (
    SELECT max(e.created_at) AS cancelled_at
    FROM public.order_events e
    WHERE e.order_id = o.id AND e.to_status = 'cancelled'
  ) c
  WHERE o.status = 'cancelled'
    AND NOT o.cod
    AND c.cancelled_at IS NOT NULL
    AND EXISTS (
      SELECT 1 FROM public.order_payment_checkouts(o.id) pc
      JOIN public.payments p ON p.checkout_group_id = pc.checkout_group_id
      WHERE p.status = 'success')
    AND NOT EXISTS (
      SELECT 1 FROM public.refunds rf WHERE rf.order_id = o.id AND rf.status = 'completed')
  ORDER BY due_at
  LIMIT {ROW_LIMIT + 1}
) r;
"""


class RefundOwedRow(BaseModel):
    order_id: UUID
    vendor_name: str
    cancelled_at: datetime
    due_at: datetime
    hours_left: float
    overdue: bool
    refund_started: bool
    released_to_shop: bool = False


class RefundsOwedBoardOut(BaseModel):
    promise_hours: int
    has_more: bool = False
    items: list[RefundOwedRow]


def _timestamp(value: Any) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _rows_from_script(now: datetime) -> list[RefundOwedRow]:
    result = run_sql_script(_OWED_SQL)
    if not result.ok or not result.rows:
        raise AppError(
            code="board_query_failed",
            message="Failed to load refunds owed",
            http_status=500,
            details={"error": result.error},
        )
    raw = json.loads(result.rows[0])
    items: list[RefundOwedRow] = []
    for row in raw if isinstance(raw, list) else []:
        due = _timestamp(row["due_at"])
        hours_left = round((due - now).total_seconds() / 3600, 1)
        items.append(
            RefundOwedRow(
                order_id=row["order_id"],
                vendor_name=str(row.get("vendor_name") or ""),
                cancelled_at=_timestamp(row["cancelled_at"]),
                due_at=due,
                hours_left=hours_left,
                overdue=due < now,
                refund_started=bool(row.get("refund_started")),
                released_to_shop=bool(row.get("released_to_shop")),
            )
        )
    return items


@boards_router.get("/refunds-owed", response_model=RefundsOwedBoardOut)
def refunds_owed_board() -> RefundsOwedBoardOut:
    rows = _rows_from_script(datetime.now(UTC))
    return RefundsOwedBoardOut(
        promise_hours=REFUND_PROMISE_HOURS,
        has_more=len(rows) > ROW_LIMIT,
        items=rows[:ROW_LIMIT],
    )


admin_router.include_router(boards_router)
