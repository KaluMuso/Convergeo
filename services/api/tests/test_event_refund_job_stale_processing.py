"""#1243: jobs stranded in ``processing`` are re-queued by the sweep."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

from app.services.events import refund_jobs as rj

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def test_requeue_sql_targets_only_stale_processing() -> None:
    captured: list[str] = []

    def fake(script: str) -> SimpleNamespace:
        captured.append(script)
        return SimpleNamespace(ok=True, rows=["a", "b"])

    with patch.object(rj, "run_sql_script", side_effect=fake):
        count = rj.requeue_stale_processing_jobs(now=NOW)
    assert count == 2
    sql = captured[0]
    assert "WHERE status = 'processing'" in sql
    assert "locked_at <" in sql and "15 minutes" in sql
    assert "'manual_review' ELSE 'queued'" in sql
    assert f"attempts >= {rj.MAX_JOB_ATTEMPTS}" in sql


def test_requeue_failure_returns_zero() -> None:
    with patch.object(
        rj, "run_sql_script", return_value=SimpleNamespace(ok=False, rows=[], error="x")
    ):
        assert rj.requeue_stale_processing_jobs(now=NOW) == 0


def test_sweep_requeues_before_listing() -> None:
    order: list[str] = []

    def _requeue(**_: object) -> int:
        order.append("r")
        return 0

    def _list(**_: object) -> list[str]:
        order.append("l")
        return []

    with (
        patch.object(rj, "requeue_stale_processing_jobs", side_effect=_requeue),
        patch.object(rj, "_list_candidate_job_ids", side_effect=_list),
    ):
        result = rj.sweep_event_refund_jobs(object(), now=NOW)  # type: ignore[arg-type]
    assert order == ["r", "l"]
    assert result.scanned == 0
