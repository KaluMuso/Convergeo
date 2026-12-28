"""Starting a return: one locked step per order item, shared by both return lanes.

A return covers its whole order line (the row has no quantity), so an item may have only
one open or finished return. The check and the insert run in one transaction that holds the
item's row lock, so of two requests at the same moment the second sees the first one's row.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal

from app.errors import AppError
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import sql_uuid
from app.services.returns.statuses import (
    DISPUTE_ENDED_WITHOUT_REFUND,
    DISPUTE_FULL_REFUND,
    LIVE_RETURN_STATUSES,
)

__all__ = ["LIVE_RETURN_STATUSES", "start_return"]


def _refuse_item_in_dispute() -> AppError:
    return AppError(
        code="return_item_in_dispute",
        message=(
            "This item is part of a dispute that is still open, or that ended with a refund. "
            "It cannot also be returned."
        ),
        http_status=409,
    )


def start_return(
    *,
    return_id: str,
    order_item_id: str,
    lane: Literal[1, 2],
    evidence_paths: list[str],
    fee_breakdown: Mapping[str, int | str],
) -> dict[str, Any] | None:
    """Save the return as ``requested``, or answer None when the item already has one.

    Only the item is locked, so other items of the same order are not held up. The check is
    its own statement after the lock: it then sees what the request it waited for saved.

    While the order has a dispute that is open or ended with a refund, an item the dispute is
    about cannot be returned: a refund for it would be paid twice, by the return and by the
    dispute. A dispute is about an item when that item has a rejected return (the shop's
    refusal, or the buyer's contest of it, is how most disputes start), and about every item
    when no item of the order has one (a dispute opened on the order itself). Only a shop's
    refusal of a faulty return (lane 1) made before the dispute opened counts as that: a refusal
    made later, or a change-of-mind return that failed, does not turn an order dispute into one
    about a single item, and neither does a refusal an earlier dispute already covered.
    Another item,
    in a dispute that is about a refused item, stays returnable; after a full refund no item
    is returnable. Raises ``return_item_in_dispute`` (409).
    """
    item_sql = sql_uuid(order_item_id, "order_item_id")
    live_sql = ",".join(sql_literal(status) for status in LIVE_RETURN_STATUSES)
    ended_sql = ",".join(sql_literal(status) for status in DISPUTE_ENDED_WITHOUT_REFUND)
    full_sql = ",".join(sql_literal(status) for status in DISPUTE_FULL_REFUND)
    paths_sql = f"{sql_literal(json.dumps(evidence_paths))}::jsonb"
    result = run_sql_script(f"""
BEGIN;
SELECT id FROM public.order_items WHERE id = {item_sql} FOR UPDATE;
WITH in_dispute AS (
  SELECT EXISTS (
    SELECT 1
      FROM public.order_items oi
      JOIN public.disputes d ON d.order_id = oi.order_id
     WHERE oi.id = {item_sql}
       AND d.status NOT IN ({ended_sql})
       AND (d.status IN ({full_sql})
            OR EXISTS (SELECT 1 FROM public.returns r
                     WHERE r.order_item_id = oi.id AND r.status = 'rejected'
                       AND r.lane = 1 AND r.updated_at <= d.created_at)
            OR NOT EXISTS (SELECT 1 FROM public.returns r2
                             JOIN public.order_items oi2 ON oi2.id = r2.order_item_id
                            WHERE oi2.order_id = oi.order_id AND r2.status = 'rejected'
                             AND r2.lane = 1 AND r2.updated_at <= d.created_at
                             AND NOT EXISTS (SELECT 1 FROM public.disputes d0
                                              WHERE d0.order_id = d.order_id
                                                AND d0.created_at < d.created_at
                                                AND r2.updated_at <= d0.created_at)))
  ) AND NOT EXISTS (
    SELECT 1 FROM public.returns r3
     WHERE r3.order_item_id = {item_sql} AND r3.status IN ({live_sql})
  ) AS blocked
), started AS (
  INSERT INTO public.returns
    (id, order_item_id, lane, evidence_paths, fee_breakdown, status)
  SELECT {sql_uuid(return_id, "return_id")}, {item_sql}, {int(lane)},
    ARRAY(SELECT jsonb_array_elements_text({paths_sql})),
    {sql_literal(json.dumps(dict(fee_breakdown)))}::jsonb, 'requested'
  WHERE NOT (SELECT blocked FROM in_dispute)
    AND NOT EXISTS (
    SELECT 1 FROM public.returns r
    WHERE r.order_item_id = {item_sql} AND r.status IN ({live_sql})
  )
  RETURNING *
)
SELECT json_build_object(
  'started', (SELECT row_to_json(started) FROM started),
  'blocked', (SELECT blocked FROM in_dispute))::text;
COMMIT;
""")
    found = [row for row in result.rows if row.startswith("{")]
    if not result.ok or not found:
        raise RuntimeError(f"starting the return failed: {result.error}")
    answer = json.loads(found[-1])
    if answer["started"] is None and answer["blocked"]:
        raise _refuse_item_in_dispute()
    started = answer["started"]
    return dict(started) if started is not None else None
