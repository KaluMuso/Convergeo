"""#1220: every snapshot line is captured, even when listing ids repeat (no DB)."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.commissions import engine
from app.services.ledger.templates import LedgerTemplate


class _Posted:
    def __init__(self, key: str) -> None:
        self.id = f"txn-{key}"


def _capture(monkeypatch: pytest.MonkeyPatch, snapshot: dict[str, Any]) -> dict[str, int]:
    posted: dict[str, int] = {}

    def fake_post(**kwargs: Any) -> _Posted:
        assert kwargs["template"] == LedgerTemplate.COMMISSION_CAPTURE
        key = kwargs["idempotency_key"]
        # Mirror post_transaction: an existing key is a no-op.
        posted.setdefault(key, kwargs["gross_ngwee"])
        return _Posted(key)

    monkeypatch.setattr(engine, "post_transaction", fake_post)
    engine.capture_order_commission(
        order_id="o1", commission_snapshot=snapshot, idempotency_key_prefix="release-o1"
    )
    return posted


def _line(listing: str | None, total: int) -> dict[str, Any]:
    return {"listing_id": listing, "category_key": "default", "rate_bps": 1000,
            "line_total_ngwee": total}


def test_split_lines_same_listing_are_all_captured(monkeypatch: pytest.MonkeyPatch) -> None:
    snap = {"lines": [_line("L1", 5000), _line("L1", 5005), _line("L2", 100)]}
    posted = _capture(monkeypatch, snap)
    assert sum(posted.values()) == 10105
    assert len(posted) == 3


def test_first_line_keeps_legacy_key(monkeypatch: pytest.MonkeyPatch) -> None:
    posted = _capture(monkeypatch, {"lines": [_line("L1", 5000), _line("L1", 5005)]})
    assert "release-o1-commission-L1" in posted
    assert "release-o1-commission-L1-1" in posted


def test_keys_stable_across_reruns(monkeypatch: pytest.MonkeyPatch) -> None:
    snap = {"lines": [_line("L1", 5000), _line("L1", 5005)]}
    assert set(_capture(monkeypatch, snap)) == set(_capture(monkeypatch, snap))


def test_lines_without_listing_use_index(monkeypatch: pytest.MonkeyPatch) -> None:
    posted = _capture(monkeypatch, {"lines": [_line(None, 5000), _line(None, 6000)]})
    assert len(posted) == 2
