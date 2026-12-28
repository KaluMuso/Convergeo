"""Stand-in for the locked step that starts a return, for tests without a database.

The real step runs in tests/test_return_started_once_pg.py.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.services.returns.start import LIVE_RETURN_STATUSES


def fake_start_return(
    returns_rows: Callable[[], list[dict[str, Any]]],
) -> Callable[..., dict[str, Any] | None]:
    """Save into the given in-memory returns table, with the same one-per-item rule."""

    def start(*, return_id: str, order_item_id: str, **values: Any) -> dict[str, Any] | None:
        rows = returns_rows()
        if any(
            row["order_item_id"] == order_item_id and row["status"] in LIVE_RETURN_STATUSES
            for row in rows
        ):
            return None
        rows.append(
            {"id": return_id, "order_item_id": order_item_id, **values, "status": "requested"}
        )
        return dict(rows[-1])

    return start
