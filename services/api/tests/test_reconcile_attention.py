"""Alerting policy for the daily reconciliation report.

Standing policy caveats (clean=False, certifiable=False, provider-fact gaps in
``issues``) must NOT page; real movement/balance findings must.
"""

from __future__ import annotations

from typing import Any

import pytest
from app.services.payments.reconcile import attention_reasons

POLICY_ONLY_SUMMARY: dict[str, Any] = {
    "movement_reconciliation_clean": True,
    "clean": False,
    "certifiable": False,
}
POLICY_ONLY_DISCREPANCIES: dict[str, Any] = {
    "issues": ["provider statement identity and opening-funds basis are undocumented"],
    "duplicate_provider_movement_ids": [],
    "late_provider_movement_ids": [],
    "matches": [{"provider_movement_id": "m1", "difference_ngwee": 0}],
    "provider_unmatched": [],
    "local_unmatched": [],
    "ambiguous": [],
}


def test_policy_caveats_only_do_not_page() -> None:
    assert attention_reasons(POLICY_ONLY_SUMMARY, POLICY_ONLY_DISCREPANCIES) == []


@pytest.mark.parametrize(
    "key",
    [
        "provider_unmatched",
        "local_unmatched",
        "ambiguous",
        "duplicate_provider_movement_ids",
        "late_provider_movement_ids",
    ],
)
def test_real_movement_findings_page(key: str) -> None:
    discrepancies = {**POLICY_ONLY_DISCREPANCIES, key: [{"identity": "x"}]}
    assert attention_reasons(POLICY_ONLY_SUMMARY, discrepancies) == [key]


def test_balance_difference_pages() -> None:
    discrepancies = {**POLICY_ONLY_DISCREPANCIES, "balance_diff_ngwee": -500}
    assert attention_reasons(POLICY_ONLY_SUMMARY, discrepancies) == ["balance_difference"]


def test_amount_mismatch_in_a_match_pages() -> None:
    discrepancies = {
        **POLICY_ONLY_DISCREPANCIES,
        "matches": [{"provider_movement_id": "m1", "difference_ngwee": 100}],
    }
    assert attention_reasons(POLICY_ONLY_SUMMARY, discrepancies) == ["amount_mismatch"]


def test_unclean_movement_reconciliation_pages_even_without_lists() -> None:
    summary = {**POLICY_ONLY_SUMMARY, "movement_reconciliation_clean": False}
    assert attention_reasons(summary, POLICY_ONLY_DISCREPANCIES) == [
        "movement_reconciliation_not_clean"
    ]


def test_legacy_summary_without_movement_flag_uses_discrepancy_keys() -> None:
    assert attention_reasons({"clean": False}, {"issues": ["x"]}) == []
    assert attention_reasons({}, {"orphaned_lenco": [{"id": "1"}]}) == ["orphaned_lenco"]
