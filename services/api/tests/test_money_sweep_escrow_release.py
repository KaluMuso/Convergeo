"""Money-path sweep: escrow release gates, fail-closed holds and sweep accounting (no DB)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.services.db import SqlResult
from app.services.escrow import release as rel
from app.services.escrow.release_accounting import ReleaseAccountingError

ORDER = "11111111-1111-1111-1111-111111111111"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def _ctx(**kw: Any) -> rel._OrderContext:
    base: dict[str, Any] = {
        "order_id": ORDER,
        "status": "delivered",
        "vendor_id": "v",
        "checkout_group_id": "g",
        "cod": False,
        "commission_snapshot": {},
        "gross_ngwee": 10_000,
        "has_open_dispute": False,
        "already_released": False,
        "buyer_confirmed": False,
        "delivered_at": NOW - timedelta(hours=1),
        "shipped_at": None,
        "has_escrow_evidence": True,
    }
    return rel._OrderContext(**{**base, **kw})


def _evaluate(**kw: Any) -> tuple[str, str, str | None]:
    args: dict[str, Any] = {
        "status": "delivered",
        "cod": False,
        "has_open_dispute": False,
        "already_released": False,
        "buyer_confirmed": False,
        "delivered_at": None,
        "shipped_at": None,
        "release_after_delivered_hours": 48,
        "release_after_shipped_days": 7,
        "now": NOW,
    }
    return rel.evaluate_release_rules(**{**args, **kw})


# --- pure rule priority -----------------------------------------------------


def test_already_released_beats_everything() -> None:
    assert (
        _evaluate(already_released=True, cod=True, has_open_dispute=True)[0] == "already_released"
    )


def test_cod_never_releases_through_escrow() -> None:
    assert _evaluate(cod=True, buyer_confirmed=True) == ("not_eligible", "cod_order", None)


def test_ineligible_status_blocks() -> None:
    for status in ("placed", "confirmed", "processing", "ready", "cancelled"):
        out, reason, _ = _evaluate(status=status, buyer_confirmed=True)
        assert (out, reason) == ("not_eligible", f"status_{status}")


def test_open_dispute_holds_even_when_buyer_confirmed() -> None:
    assert _evaluate(has_open_dispute=True, buyer_confirmed=True)[:2] == ("held", "dispute_open")


def test_buyer_confirm_releases_immediately() -> None:
    assert _evaluate(buyer_confirmed=True) == (
        "released",
        "buyer_confirm_received",
        "buyer_confirm",
    )


def test_delivered_timer_boundary() -> None:
    just_before = NOW - timedelta(hours=48) + timedelta(seconds=1)
    exactly = NOW - timedelta(hours=48)
    assert _evaluate(delivered_at=just_before)[1] == "timers_not_met"
    assert _evaluate(delivered_at=exactly) == ("released", "auto_after_delivered", "auto_delivered")


def test_shipped_fallback_only_when_not_delivered() -> None:
    old = NOW - timedelta(days=8)
    assert _evaluate(status="shipped", shipped_at=old)[2] == "shipped_fallback"
    # Delivered recently: the shipped fallback must not bypass the delivered timer.
    out = _evaluate(status="delivered", shipped_at=old, delivered_at=NOW - timedelta(hours=1))
    assert out[:2] == ("not_eligible", "timers_not_met")
    assert _evaluate(status="shipped", shipped_at=NOW - timedelta(days=6))[1] == "timers_not_met"


def test_no_timestamps_means_not_eligible() -> None:
    assert _evaluate(status="shipped")[:2] == ("not_eligible", "timers_not_met")


# --- small helpers ----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("garbage", None),
        ("2026-12-10T10:00:00Z", datetime(2026, 12, 10, 10, tzinfo=UTC)),
        ("2026-12-10T12:00:00+02:00", datetime(2026, 12, 10, 10, tzinfo=UTC)),
        ("2026-12-10T10:00:00", datetime(2026, 12, 10, 10, tzinfo=UTC)),
    ],
)
def test_parse_timestamp(raw: str | None, expected: datetime | None) -> None:
    assert rel._parse_timestamp(raw) == expected


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (SqlResult(ok=True, rows=["72"]), 72),
        (SqlResult(ok=True, rows=['"24"']), 24),
        (SqlResult(ok=True, rows=["-5"]), 9),
        (SqlResult(ok=True, rows=["1.5"]), 9),
        (SqlResult(ok=True, rows=["null"]), 9),
        (SqlResult(ok=True, rows=[]), 9),
        (SqlResult(ok=False, rows=[], error="x"), 9),
    ],
)
def test_read_config_int_falls_back_to_default(
    monkeypatch: pytest.MonkeyPatch, result: SqlResult, expected: int
) -> None:
    monkeypatch.setattr(rel, "run_sql_script", lambda _s: result)
    assert rel._read_config_int("k", 9) == expected


def test_already_released_requires_ok_and_row(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rel, "run_sql_script", lambda _s: SqlResult(ok=True, rows=["t"]))
    assert rel._already_released(ORDER) is True
    monkeypatch.setattr(rel, "run_sql_script", lambda _s: SqlResult(ok=True, rows=[]))
    assert rel._already_released(ORDER) is False
    monkeypatch.setattr(rel, "run_sql_script", lambda _s: SqlResult(ok=False, rows=["t"]))
    assert rel._already_released(ORDER) is False


def test_dispute_lookup_failure_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_o: str, **_k: object) -> bool:
        raise ReleaseAccountingError("down")

    monkeypatch.setattr(rel, "order_has_open_dispute", boom)
    assert rel._has_open_dispute(ORDER) is None
    monkeypatch.setattr(rel, "order_has_open_dispute", lambda _o, **_k: True)
    assert rel._has_open_dispute(ORDER) is True


def test_compute_net_never_negative(monkeypatch: pytest.MonkeyPatch) -> None:
    class _C:
        commission_ngwee = 1_500

    monkeypatch.setattr(rel, "compute_order_commission", lambda _s: _C())
    assert rel.compute_net_ngwee(gross_ngwee=10_000, commission_snapshot={}) == 8_500
    assert rel.compute_net_ngwee(gross_ngwee=1_500, commission_snapshot={}) == 0
    with pytest.raises(ValueError):
        rel.compute_net_ngwee(gross_ngwee=1_000, commission_snapshot={})


def test_release_idempotency_key_is_per_order() -> None:
    assert rel.release_idempotency_key(ORDER) == f"release-{ORDER}"


# --- evaluate_and_release early exits (nothing is ever posted) --------------


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"ctx": _ctx(), "posted": [], "blocked": None}
    monkeypatch.setattr(rel, "_load_order_context", lambda _o, **_k: state["ctx"])
    monkeypatch.setattr(rel, "_read_config_int", lambda _k, d: d)
    monkeypatch.setattr(rel, "release_blocked_reason", lambda **_k: state["blocked"])
    monkeypatch.setattr(
        rel,
        "_post_release",
        lambda **k: state["posted"].append(k) or "txn",
    )
    return state


def _go() -> rel.ReleaseResult:
    return rel.evaluate_and_release(None, ORDER, now=NOW)  # type: ignore[arg-type]


def test_missing_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rel, "_load_order_context", lambda _o, **_k: None)
    r = _go()
    assert (r.outcome, r.reason) == ("not_eligible", "order_not_found")


def test_already_released_is_idempotent_even_if_refunded(wired: dict[str, Any]) -> None:
    wired["ctx"] = _ctx(already_released=True)
    wired["blocked"] = "order_refunded"
    assert _go().outcome == "already_released"
    assert wired["posted"] == []


def test_unpaid_prepaid_never_releases(wired: dict[str, Any]) -> None:
    wired["ctx"] = _ctx(has_escrow_evidence=False, buyer_confirmed=True)
    r = _go()
    assert (r.outcome, r.reason) == ("not_eligible", "unpaid")
    assert wired["posted"] == []


def test_blocked_reason_wins(wired: dict[str, Any]) -> None:
    wired["blocked"] = "order_cancelled"
    wired["ctx"] = _ctx(buyer_confirmed=True)
    r = _go()
    assert (r.outcome, r.reason) == ("not_eligible", "order_cancelled")


def test_unknown_dispute_state_holds_fail_closed(wired: dict[str, Any]) -> None:
    wired["ctx"] = _ctx(has_open_dispute=None, buyer_confirmed=True)
    r = _go()
    assert (r.outcome, r.reason) == ("held", "dispute_lookup_failed")
    assert wired["posted"] == []


def test_open_dispute_holds(wired: dict[str, Any]) -> None:
    wired["ctx"] = _ctx(has_open_dispute=True, buyer_confirmed=True)
    assert _go().reason == "dispute_open"
    assert wired["posted"] == []


def test_timers_not_met(wired: dict[str, Any]) -> None:
    r = _go()  # delivered 1h ago, no buyer confirm
    assert (r.outcome, r.reason) == ("not_eligible", "timers_not_met")


def test_shipped_with_failed_dispatch_never_releases_on_timer(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(status="shipped", delivered_at=None, shipped_at=NOW - timedelta(days=9))
    for status in ("failed", "cancelled"):
        monkeypatch.setattr(rel, "latest_dispatch_status", lambda _o, s=status: s)
        r = _go()
        assert (r.outcome, r.reason) == ("held", f"dispatch_{status}")
    assert wired["posted"] == []


def test_shipped_dispatch_lookup_failure_holds(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(status="shipped", delivered_at=None, shipped_at=NOW - timedelta(days=9))

    def boom(_o: str) -> str:
        raise ReleaseAccountingError("x")

    monkeypatch.setattr(rel, "latest_dispatch_status", boom)
    r = _go()
    assert (r.outcome, r.reason) == ("held", "dispatch_lookup_failed")


def test_delivery_fee_ledger_lookup_failure_holds(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(buyer_confirmed=True, delivery_fee_ngwee=2_000)

    def boom(_o: str) -> bool:
        raise ReleaseAccountingError("x")

    monkeypatch.setattr(rel, "delivery_fee_already_captured", boom)
    r = _go()
    assert (r.outcome, r.reason) == ("held", "ledger_lookup_failed")
    assert wired["posted"] == []


def test_fully_refunded_remainder_is_not_released(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(buyer_confirmed=True)
    monkeypatch.setattr(rel, "order_has_refund_remainder", lambda _o: True)
    monkeypatch.setattr(rel, "release_remainder_snapshot", lambda _o: (0, 0, 0))
    r = _go()
    assert (r.outcome, r.reason) == ("not_eligible", "order_refunded")
    assert wired["posted"] == []


def test_refund_lookup_failure_holds(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(buyer_confirmed=True, delivery_fee_ngwee=2_000)
    monkeypatch.setattr(rel, "delivery_fee_already_captured", lambda _o: False)
    monkeypatch.setattr(rel, "order_has_refund_remainder", lambda _o: True)
    monkeypatch.setattr(rel, "release_remainder_snapshot", lambda _o: (5_000, 0, 0))

    def boom(_o: str) -> int:
        raise ReleaseAccountingError("x")

    monkeypatch.setattr(rel, "delivery_fee_refunded_ngwee", boom)
    r = _go()
    assert (r.outcome, r.reason) == ("held", "refund_lookup_failed")


def test_refund_remainder_check_failure_holds_fail_closed(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(buyer_confirmed=True)
    monkeypatch.setattr(rel, "delivery_fee_already_captured", lambda _o: False)

    def boom(_o: str) -> bool:
        raise ReleaseAccountingError("x")

    monkeypatch.setattr(rel, "order_has_refund_remainder", boom)
    r = _go()
    assert (r.outcome, r.reason) == ("held", "ledger_lookup_failed")
    assert wired["posted"] == []


def test_remainder_snapshot_failure_holds_instead_of_reading_zero(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(buyer_confirmed=True)
    monkeypatch.setattr(rel, "delivery_fee_already_captured", lambda _o: False)
    monkeypatch.setattr(rel, "order_has_refund_remainder", lambda _o: True)

    def boom(_o: str) -> tuple[int, int, int]:
        raise ReleaseAccountingError("x")

    monkeypatch.setattr(rel, "release_remainder_snapshot", boom)
    r = _go()
    # A failed read must never look like "nothing left" (order_refunded).
    assert (r.outcome, r.reason) == ("held", "ledger_lookup_failed")
    assert wired["posted"] == []


class _Stop(Exception):
    pass


def _gross_seen_by_scaling(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    seen: dict[str, int] = {}

    def spy(_snap: Any, *, target_gross_ngwee: int, original_gross_ngwee: int) -> Any:
        seen["target"] = target_gross_ngwee
        raise _Stop

    monkeypatch.setattr(rel, "scale_commission_snapshot_for_gross", spy)
    return seen


def test_retry_after_crash_rebuilds_the_escrow_the_first_attempt_saw(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    # 8,000 left in escrow after a partial refund; 1,000 commission was already
    # captured by the crashed first attempt. Vendor gross must still be 8,000 (not 7,000).
    wired["ctx"] = _ctx(buyer_confirmed=True, delivery_fee_ngwee=0)
    monkeypatch.setattr(rel, "delivery_fee_already_captured", lambda _o: False)
    monkeypatch.setattr(rel, "order_has_refund_remainder", lambda _o: True)
    monkeypatch.setattr(rel, "release_remainder_snapshot", lambda _o: (7_000, 1_000, 0))
    seen = _gross_seen_by_scaling(monkeypatch)
    with pytest.raises(_Stop):
        _go()
    assert seen["target"] == 8_000


def test_retry_after_fee_capture_keeps_fee_out_of_vendor_gross(
    monkeypatch: pytest.MonkeyPatch, wired: dict[str, Any]
) -> None:
    wired["ctx"] = _ctx(buyer_confirmed=True, delivery_fee_ngwee=2_000)
    monkeypatch.setattr(rel, "delivery_fee_already_captured", lambda _o: False)
    monkeypatch.setattr(rel, "order_has_refund_remainder", lambda _o: True)
    monkeypatch.setattr(rel, "delivery_fee_refunded_ngwee", lambda _o: 0)
    # 4,000 left now; 1,000 commission and 2,000 delivery fee already captured.
    monkeypatch.setattr(rel, "release_remainder_snapshot", lambda _o: (4_000, 1_000, 2_000))
    seen = _gross_seen_by_scaling(monkeypatch)
    with pytest.raises(_Stop):
        _go()
    assert seen["target"] == 5_000  # 7,000 rebuilt escrow minus the 2,000 fee


# --- sweep ------------------------------------------------------------------


def test_sweep_counts_outcomes(monkeypatch: pytest.MonkeyPatch) -> None:
    outcomes = iter(["released", "held", "already_released", "not_eligible", "released"])
    monkeypatch.setattr(rel, "_list_release_candidate_ids", lambda: ["a", "b", "c", "d", "e"])
    monkeypatch.setattr(
        rel,
        "evaluate_and_release",
        lambda _s, oid, now=None: rel.ReleaseResult(oid, next(outcomes), "r"),  # type: ignore[arg-type]
    )
    res = rel.sweep_escrow_releases(None)  # type: ignore[arg-type]
    assert (res.scanned, res.released, res.held, res.already_released, res.not_eligible) == (
        5,
        2,
        1,
        1,
        1,
    )


def test_candidate_list_is_empty_on_sql_failure_and_excludes_cod(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[str] = []

    def fake(script: str) -> SqlResult:
        seen.append(script)
        return SqlResult(ok=False, rows=["x"], error="e")

    monkeypatch.setattr(rel, "run_sql_script", fake)
    assert rel._list_release_candidate_ids() == []
    assert "cod = false" in seen[0]
    assert "'placed'" not in seen[0]
