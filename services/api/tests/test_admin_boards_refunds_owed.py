"""Time maths of the read-only Refunds owed board (no database needed)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import patch

PAID_ORDER = "c2000000-0000-0000-0000-000000000001"


def test_the_board_marks_a_late_row_and_counts_hours_left() -> None:

    from app.routers import admin_boards_refunds_owed as board

    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    late = {
        "order_id": PAID_ORDER,
        "vendor_name": "A",
        "cancelled_at": "2026-12-24T11:59:00Z",
        "due_at": "2026-12-25T11:59:00Z",
        "refund_started": False,
    }
    soon = {**late, "cancelled_at": "2026-12-24T18:00:00Z", "due_at": "2026-12-25T18:00:00Z"}

    class _Result:
        ok = True
        error = None
        rows = [json.dumps([late, soon])]

    with patch.object(board, "run_sql_script", return_value=_Result()):
        items = board._rows_from_script(now)
    assert items[0].overdue is True
    assert items[1].overdue is False
    assert items[1].hours_left == 6.0


def test_the_board_says_when_the_list_is_cut_off() -> None:
    from app.routers import admin_boards_refunds_owed as board

    row = {
        "order_id": PAID_ORDER,
        "vendor_name": "A",
        "cancelled_at": "2026-12-24T11:59:00Z",
        "due_at": "2026-12-25T11:59:00Z",
        "refund_started": False,
    }

    class _Result:
        ok = True
        error = None
        rows = [json.dumps([row] * (board.ROW_LIMIT + 1))]

    with patch.object(board, "run_sql_script", return_value=_Result()):
        out = board.refunds_owed_board()
    assert out.has_more is True
    assert len(out.items) == board.ROW_LIMIT
