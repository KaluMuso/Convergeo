"""Starting a return: one locked step per order item, shared by both return lanes.

A return covers its whole order line (the row has no quantity), so an item may have only
one open or finished return. The check and the insert run in one transaction that holds the
item's row lock, so of two requests at the same moment the second sees the first one's row.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal

from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import sql_uuid

#: A return in any of these states already owns the item's refund (a rejected one does not).
LIVE_RETURN_STATUSES = ("requested", "approved", "awaiting_hand_refund", "completed")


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
    """
    item_sql = sql_uuid(order_item_id, "order_item_id")
    live_sql = ",".join(sql_literal(status) for status in LIVE_RETURN_STATUSES)
    paths_sql = f"{sql_literal(json.dumps(evidence_paths))}::jsonb"
    result = run_sql_script(f"""
BEGIN;
SELECT id FROM public.order_items WHERE id = {item_sql} FOR UPDATE;
WITH started AS (
  INSERT INTO public.returns
    (id, order_item_id, lane, evidence_paths, fee_breakdown, status)
  SELECT {sql_uuid(return_id, "return_id")}, {item_sql}, {int(lane)},
    ARRAY(SELECT jsonb_array_elements_text({paths_sql})),
    {sql_literal(json.dumps(dict(fee_breakdown)))}::jsonb, 'requested'
  WHERE NOT EXISTS (
    SELECT 1 FROM public.returns r
    WHERE r.order_item_id = {item_sql} AND r.status IN ({live_sql})
  )
  RETURNING *
)
SELECT json_build_object('started', (SELECT row_to_json(started) FROM started))::text;
COMMIT;
""")
    found = [row for row in result.rows if row.startswith("{")]
    if not result.ok or not found:
        raise RuntimeError(f"starting the return failed: {result.error}")
    started = json.loads(found[-1])["started"]
    return dict(started) if started is not None else None
