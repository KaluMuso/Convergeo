"""Close change-of-mind returns whose refund is already paid.

A change-of-mind return is closed right after its refund completes. If that one update fails
(a database blip), the refund is done, its payout is final and is never looked at again, so
nothing would close the return later. This runs with every payout retry tick and closes any
such return, with the same rules as the first try: lane 2, still ``requested``, and the refund
key is exactly ``return-{id}``. A faulty-item return (``return-{id}-refund``) never matches.
"""

from __future__ import annotations

import logging

from app.services.orders.audit import run_sql_script

logger = logging.getLogger(__name__)


def close_refunded_returns() -> int:
    """Close every such return in one statement. A failure is logged and tried next time."""
    result = run_sql_script(
        """
WITH closed AS (
  UPDATE public.returns r SET status = 'completed'
  FROM public.refunds f
  WHERE r.lane = 2
    AND r.status = 'requested'
    AND f.source_key = 'return-' || r.id::text
    AND f.status = 'completed'
  RETURNING r.id
)
SELECT count(*)::text FROM closed;
"""
    )
    if not result.ok or not result.rows:
        logger.error("could not close returns whose refund is paid: %s", result.error)
        return 0
    return int(result.rows[-1])
