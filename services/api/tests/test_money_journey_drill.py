"""Cassette + failure-path coverage for the nightly staging money journey evaluator."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/drills/money_journey.py"
CASSETTE = SCRIPT.parent / "fixtures" / "money_journey_cassette.json"


@pytest.fixture
def journey() -> Any:
    spec = importlib.util.spec_from_file_location("money_journey_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    try:
        yield module
    finally:
        sys.modules.pop(spec.name, None)


@pytest.fixture
def cassette() -> dict[str, Any]:
    return json.loads(CASSETTE.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _step(obs: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(o for o in obs if o["step"] == name)


@pytest.mark.parametrize("name", ["happy", "cancel", "return"])
def test_recorded_scenarios_pass(journey: Any, cassette: dict[str, Any], name: str) -> None:
    result = journey.evaluate_scenario(name, cassette["scenarios"][name])
    assert result.status.value == "PASS", [a for a in result.assertions if not a.passed]


def test_ledger_imbalance_at_any_step_fails(journey: Any, cassette: dict[str, Any]) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["happy"])
    _step(obs, "verify_pickup")["ledger_sum_ngwee"] = 1
    result = journey.evaluate_scenario("happy", obs)
    assert result.status.value == "FAIL"
    assert any(
        a.name == "verify_pickup.global_ledger_balanced" and not a.passed for a in result.assertions
    )


def test_wrong_order_state_fails(journey: Any, cassette: dict[str, Any]) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["happy"])
    _step(obs, "vendor_pack")["order_status"] = "confirmed"
    assert journey.evaluate_scenario("happy", obs).status.value == "FAIL"


def test_cancelled_order_must_never_release_to_vendor(
    journey: Any, cassette: dict[str, Any]
) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["cancel"])
    _step(obs, "vendor_reject")["kind_counts"]["release_to_vendor"] = 1
    result = journey.evaluate_scenario("cancel", obs)
    assert result.status.value == "FAIL"


def test_release_before_completion_is_a_failure(journey: Any, cassette: dict[str, Any]) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["happy"])
    _step(obs, "verify_pickup")["kind_counts"]["release_to_vendor"] = 1
    assert journey.evaluate_scenario("happy", obs).status.value == "FAIL"


def test_escrow_must_be_fully_released_and_never_exceed_total(
    journey: Any, cassette: dict[str, Any]
) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["happy"])
    _step(obs, "release")["escrow_held_ngwee"] = 100
    assert journey.evaluate_scenario("happy", obs).status.value == "FAIL"
    obs = copy.deepcopy(cassette["scenarios"]["happy"])
    _step(obs, "paid")["escrow_held_ngwee"] = 30_000  # more than the order total
    assert journey.evaluate_scenario("happy", obs).status.value == "FAIL"


def test_missing_pickup_pin_fails(journey: Any, cassette: dict[str, Any]) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["happy"])
    _step(obs, "ready_for_pickup")["pin_valid"] = False
    assert journey.evaluate_scenario("happy", obs).status.value == "FAIL"


def test_missing_step_is_reported_not_skipped(journey: Any, cassette: dict[str, Any]) -> None:
    obs = [o for o in cassette["scenarios"]["happy"] if o["step"] != "payout"]
    result = journey.evaluate_scenario("happy", obs)
    assert result.status.value == "FAIL"
    assert "payout" in result.detail


def test_return_without_refund_fails(journey: Any, cassette: dict[str, Any]) -> None:
    obs = copy.deepcopy(cassette["scenarios"]["return"])
    _step(obs, "return_accepted")["refund_id"] = None
    assert journey.evaluate_scenario("return", obs).status.value == "FAIL"


def test_observations_never_carry_the_pin(cassette: dict[str, Any]) -> None:
    text = json.dumps(cassette)
    assert '"pin"' not in text


def test_live_mode_without_config_is_blocked_not_pass(
    journey: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for var in ("DRILL_VENDOR_TOKEN", "DRILL_BUYER_TOKEN", "DRILL_ORDER_ID", "LENCO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LENCO_ENV", "production")
    report = tmp_path / "r.json"
    code = journey.main(["--mode", "live", "--scenario", "happy", "--report", str(report)])
    assert code == 2
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["verdict"] == "BLOCKED_EXTERNAL"
    assert any("LENCO_ENV" in b for b in data["blockers"])


def _orders(*orders: dict[str, Any]) -> dict[str, Any]:
    return {
        "groups": [
            {"checkout_group_id": "g", "created_at": o.pop("_at"), "orders": [o]} for o in orders
        ]
    }


def _order(oid: str, at: str, **over: Any) -> dict[str, Any]:
    base = {
        "_at": at,
        "id": oid,
        "status": "placed",
        "paid": True,
        "payment_mode": "prepaid",
        "fulfilment": "pickup",
    }
    base.update(over)
    return base


def test_picks_newest_paid_prepaid_placed_pickup_order(journey: Any) -> None:
    resp = _orders(
        _order("old", "2026-12-01T00:00:00Z"),
        _order("new", "2026-12-05T00:00:00Z"),
        _order("unpaid", "2026-12-06T00:00:00Z", paid=False),
        _order("cod", "2026-12-06T01:00:00Z", payment_mode="cod"),
        _order("delivery", "2026-12-06T02:00:00Z", fulfilment="delivery"),
        _order("done", "2026-12-06T03:00:00Z", status="completed"),
    )
    assert journey.pick_fresh_paid_pickup_order(resp)["id"] == "new"
    assert journey.pick_fresh_paid_pickup_order({"groups": []}) is None


def test_sign_in_uses_anon_key_and_public_verify_only(
    journey: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    seen: dict[str, Any] = {}

    def fake_post(url: str, **kw: Any) -> httpx.Response:
        seen.update(url=url, **kw)
        return httpx.Response(200, json={"access_token": "tok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    token = journey.sign_in_with_test_otp("https://x.supabase.co/", "anon", "+260000", "123456")
    assert token == "tok"
    assert seen["url"] == "https://x.supabase.co/auth/v1/verify"
    assert seen["headers"]["apikey"] == "anon"
    assert "Authorization" not in seen["headers"]  # never the service role


def test_sign_in_without_token_raises(journey: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kw: httpx.Response(200, json={}, request=httpx.Request("POST", url)),
    )
    with pytest.raises(RuntimeError):
        journey.sign_in_with_test_otp("https://x.supabase.co", "anon", "+260000", "123456")


# --- vendor-funded K2 single-use coupon scenarios -------------------------------------


@pytest.mark.parametrize("name", ["coupon_happy", "coupon_cancel", "coupon_return"])
def test_coupon_scenarios_pass_on_modelled_cassette(
    journey: Any, cassette: dict[str, Any], name: str
) -> None:
    result = journey.evaluate_scenario(name, cassette["scenarios"][name])
    assert result.status.value == "PASS", [a for a in result.assertions if not a.passed]


def test_nightly_all_excludes_coupon_scenarios(journey: Any) -> None:
    assert journey._scenario_names("all") == ["happy", "cancel", "return"]
    assert journey._scenario_names("coupon-all") == [
        "coupon_happy",
        "coupon_cancel",
        "coupon_return",
    ]


def _coupon(cassette: dict[str, Any], name: str = "coupon_happy") -> list[dict[str, Any]]:
    return copy.deepcopy(cassette["scenarios"][name])  # type: ignore[no-any-return]


@pytest.mark.parametrize(
    ("step", "field", "bad"),
    [
        ("paid", "order_total_ngwee", 25_000),  # customer charged without the K2 off
        ("paid", "discount_ngwee", 300),
        ("paid", "coupon_funder", "platform"),
        ("paid", "single_use_probe", "allowed"),  # a second use was accepted
        ("paid", "redemption_status", "reserved"),
        ("paid", "coupon_uses_count", 2),
        ("paid", "marketing_expense_ngwee", 200),  # platform paid for a vendor coupon
        ("release", "vendor_released_ngwee", 24_800),  # vendor released the full price
        ("release", "commission_ngwee", 0),
    ],
)
def test_coupon_money_regressions_fail(
    journey: Any, cassette: dict[str, Any], step: str, field: str, bad: Any
) -> None:
    obs = _coupon(cassette)
    _step(obs, step)[field] = bad
    result = journey.evaluate_scenario("coupon_happy", obs)
    assert result.status.value == "FAIL"


def test_coupon_return_refund_must_equal_amount_paid(
    journey: Any, cassette: dict[str, Any]
) -> None:
    for bad in (25_000, 24_600, 0):
        obs = _coupon(cassette, "coupon_return")
        _step(obs, "return_accepted")["refund_ngwee"] = bad
        assert journey.evaluate_scenario("coupon_return", obs).status.value == "FAIL"
    obs = _coupon(cassette, "coupon_return")
    _step(obs, "return_accepted")["refund_promo_return_ngwee"] = 200
    assert journey.evaluate_scenario("coupon_return", obs).status.value == "FAIL"


def test_coupon_cancel_must_account_for_every_ngwee_paid(
    journey: Any, cassette: dict[str, Any]
) -> None:
    obs = _coupon(cassette, "coupon_cancel")
    _step(obs, "vendor_reject")["refund_ngwee"] = 25_000  # refunded the K2 they never paid
    assert journey.evaluate_scenario("coupon_cancel", obs).status.value == "FAIL"


def test_coupon_order_is_not_picked_for_plain_scenarios_and_vice_versa(journey: Any) -> None:
    resp = _orders(
        _order("plain", "2026-12-05T00:00:00Z"),
        _order("k2", "2026-12-04T00:00:00Z", discount_ngwee=200),
        _order("k5", "2026-12-06T00:00:00Z", discount_ngwee=500),
    )
    assert journey.pick_fresh_paid_pickup_order(resp)["id"] == "plain"
    assert journey.pick_fresh_paid_pickup_order(resp, coupon=True)["id"] == "k2"
