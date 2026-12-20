"""Unit seam for ``feature_flags.event_organiser_advance`` (no Postgres)."""

from __future__ import annotations

from unittest.mock import patch

from app.services.db import SqlResult
from app.services.events.advance_policy import is_advance_enabled


def test_is_advance_enabled_fails_closed_when_flag_row_missing() -> None:
    with patch(
        "app.services.events.advance_policy.run_sql_script",
        return_value=SqlResult(ok=True, rows=[]),
    ):
        assert is_advance_enabled() is False


def test_is_advance_enabled_true_when_flag_on() -> None:
    with patch(
        "app.services.events.advance_policy.run_sql_script",
        return_value=SqlResult(ok=True, rows=["true"]),
    ):
        assert is_advance_enabled() is True