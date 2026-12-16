#!/usr/bin/env python3
"""Nightly staging money journey (sandbox only).

Drives a paid pickup order through its whole lifecycle via the real API and asserts,
after EVERY step, the order state and the ledger invariants:

  happy   paid -> vendor confirm -> pack -> ready for pickup -> pickup PIN verify
          -> customer confirm-received -> escrow release -> vendor payout
  cancel  paid -> vendor reject (no vendor release, escrow never paid out)
  return  happy path through completion -> customer return -> vendor accepts
          -> refund created

The pass/fail logic lives in `evaluate_scenario`, a pure function over recorded
observations, so it is unit-tested against a cassette (`fixtures/money_journey_cassette.json`)
with no network. The live runner only collects observations and then calls the same
evaluator. Sandbox/staging only: it reuses the drill's host and `LENCO_ENV=sandbox`
guards and never prints tokens or the pickup PIN.

Usage:
  python scripts/drills/money_journey.py --mode cassette
  python scripts/drills/money_journey.py --mode live --scenario happy
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

DRILLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DRILLS_DIR))

import lenco_sandbox_money_drill as drill  # noqa: E402

DEFAULT_CASSETTE = DRILLS_DIR / "fixtures" / "money_journey_cassette.json"
PIN_RE = re.compile(r"^\d{6}$")
#: The staging coupon is a vendor-funded fixed K2 (200 ngwee), single use.
COUPON_DISCOUNT_NGWEE = 200
COUPON_FLOWS = ("happy", "cancel", "return")


@dataclass(frozen=True)
class Expect:
    """What must hold right after a step."""

    step: str
    order_status: str
    #: ledger_transactions.kind -> exact count for this order after the step.
    kind_counts: dict[str, int] = field(default_factory=dict)
    #: escrow still held for the order: "full" (== order total), "zero", or "any".
    escrow: str = "any"
    #: Add the coupon assertions (vendor-funded K2 order).
    coupon: bool = False


SCENARIOS: dict[str, tuple[Expect, ...]] = {
    "happy": (
        Expect("paid", "placed", {"escrow_hold": 1, "release_to_vendor": 0}, "full"),
        Expect("vendor_confirm", "confirmed", {"release_to_vendor": 0}, "full"),
        Expect("vendor_pack", "processing", {"release_to_vendor": 0}, "full"),
        Expect("ready_for_pickup", "ready", {"release_to_vendor": 0}, "full"),
        Expect("verify_pickup", "delivered", {"release_to_vendor": 0}, "full"),
        Expect("confirm_received", "completed", {}, "any"),
        Expect(
            "release",
            "completed",
            {"commission_capture": 1, "release_to_vendor": 1},
            "zero",
        ),
        # Payouts are per vendor (not per order): assert the vendor's latest payout.
        Expect("payout", "completed", {}, "zero"),
    ),
    "cancel": (
        Expect("paid", "placed", {"escrow_hold": 1, "release_to_vendor": 0}, "full"),
        Expect(
            "vendor_reject",
            "cancelled",
            {"release_to_vendor": 0, "commission_capture": 0, "payout_executed": 0},
            "any",
        ),
    ),
    "return": (
        Expect("paid", "placed", {"escrow_hold": 1}, "full"),
        Expect("vendor_confirm", "confirmed", {}, "full"),
        Expect("vendor_pack", "processing", {}, "full"),
        Expect("ready_for_pickup", "ready", {}, "full"),
        Expect("verify_pickup", "delivered", {}, "full"),
        Expect("confirm_received", "completed", {}, "any"),
        Expect("return_submitted", "completed", {}, "any"),
        Expect("return_accepted", "completed", {}, "any"),
    ),
}


def _coupon_variant(plan: tuple[Expect, ...]) -> tuple[Expect, ...]:
    out: list[Expect] = []
    for e in plan:
        if e.step == "payout":
            # Payouts need the vendor's whole balance to clear the minimum (K200 in the
            # pilot); a single K25 coupon order never does, and payout mechanics are
            # covered by the plain `happy` scenario.
            continue
        out.append(Expect(e.step, e.order_status, dict(e.kind_counts), e.escrow, coupon=True))
    return tuple(out)


SCENARIOS.update({f"coupon_{flow}": _coupon_variant(SCENARIOS[flow]) for flow in COUPON_FLOWS})


def evaluate_coupon_step(expect: Expect, obs: dict[str, Any]) -> list[drill.AssertionResult]:
    """Pure: coupon-specific money checks for one observation."""
    p = f"{expect.step}."
    out: list[drill.AssertionResult] = []
    subtotal = obs.get("subtotal_ngwee")
    delivery = obs.get("delivery_fee_ngwee")
    discount = obs.get("discount_ngwee")
    total = obs.get("order_total_ngwee")
    out.append(drill._assert_eq(p + "coupon_discount_is_k2", COUPON_DISCOUNT_NGWEE, discount))
    out.append(drill._assert_eq(p + "coupon_funder_is_vendor", "vendor", obs.get("coupon_funder")))
    if all(isinstance(v, int) for v in (subtotal, delivery, discount, total)):
        out.append(
            drill._assert_eq(
                p + "total_is_items_plus_delivery_minus_discount",
                subtotal + delivery - discount,  # type: ignore[operator]
                total,
            )
        )
    else:
        out.append(
            drill.AssertionResult(
                name=p + "total_is_items_plus_delivery_minus_discount",
                expected="ints",
                actual="missing",
                passed=False,
            )
        )
    # A vendor-funded coupon never costs the platform anything.
    out.append(drill._assert_eq(p + "no_marketing_expense", 0, obs.get("marketing_expense_ngwee")))
    # Paid orders keep the use even if later cancelled/refunded (only unpaid ones release).
    out.append(drill._assert_eq(p + "redemption_applied", "applied", obs.get("redemption_status")))
    out.append(drill._assert_eq(p + "uses_count_is_one", 1, obs.get("coupon_uses_count")))
    if expect.step == "paid":
        out.append(
            drill._assert_eq(
                p + "second_use_refused", "COUPON_LIMIT:total", obs.get("single_use_probe")
            )
        )
    if expect.step == "release":
        released = obs.get("vendor_released_ngwee")
        commission = obs.get("commission_ngwee")
        if isinstance(subtotal, int) and isinstance(discount, int):
            out.append(
                drill._assert_eq(
                    p + "vendor_bears_discount",
                    subtotal - discount,
                    (released or 0) + (commission or 0),
                )
            )
    if expect.step == "vendor_reject":
        # Paid + rejected: every ngwee the customer paid is either still held in escrow or
        # already refunded, never partly lost to the K2 (held + refunded == amount paid).
        held = obs.get("escrow_held_ngwee")
        refunded = obs.get("refund_ngwee")
        accounted = (
            (held + refunded) if isinstance(held, int) and isinstance(refunded, int) else None
        )
        out.append(drill._assert_eq(p + "paid_amount_fully_accounted", total, accounted))
    if expect.step == "return_accepted":
        # The customer gets back exactly what they paid, never the K2 they did not.
        out.append(
            drill._assert_eq(p + "refund_equals_amount_paid", total, obs.get("refund_ngwee"))
        )
        out.append(
            drill._assert_eq(
                p + "refund_has_no_promo_return", 0, obs.get("refund_promo_return_ngwee")
            )
        )
    return out


def evaluate_step(expect: Expect, obs: dict[str, Any]) -> list[drill.AssertionResult]:
    """Pure: compare one observation with what the scenario expects."""
    out: list[drill.AssertionResult] = []
    p = f"{expect.step}."
    out.append(drill._assert_eq(p + "order_status", expect.order_status, obs.get("order_status")))
    out.append(drill._assert_eq(p + "global_ledger_balanced", 0, obs.get("ledger_sum_ngwee")))
    for kind, want in sorted(expect.kind_counts.items()):
        out.append(
            drill._assert_eq(p + f"ledger_{kind}", want, obs.get("kind_counts", {}).get(kind))
        )
    held = obs.get("escrow_held_ngwee")
    total = obs.get("order_total_ngwee")
    if expect.escrow == "full":
        out.append(drill._assert_eq(p + "escrow_held_full", total, held))
    elif expect.escrow == "zero":
        out.append(drill._assert_eq(p + "escrow_released", 0, held))
    if isinstance(held, int) and isinstance(total, int):
        out.append(
            drill.AssertionResult(
                name=p + "escrow_within_bounds",
                expected=f"0<=held<={total}",
                actual=held,
                passed=0 <= held <= total,
            )
        )
    if expect.step == "ready_for_pickup":
        out.append(
            drill._assert_eq(p + "pickup_pin_is_six_digits", True, bool(obs.get("pin_valid")))
        )
    if expect.step == "payout":
        out.append(drill._assert_eq(p + "payout_status", "paid", obs.get("payout_status")))
    if expect.step == "return_accepted":
        out.append(drill._assert_ne(p + "refund_created", None, obs.get("refund_id")))
    if expect.coupon:
        out.extend(evaluate_coupon_step(expect, obs))
    return out


def evaluate_scenario(name: str, observations: list[dict[str, Any]]) -> drill.StepResult:
    plan = SCENARIOS[name]
    assertions: list[drill.AssertionResult] = []
    by_step = {str(o.get("step")): o for o in observations}
    missing = [e.step for e in plan if e.step not in by_step]
    for expect in plan:
        obs = by_step.get(expect.step)
        if obs is None:
            assertions.append(
                drill.AssertionResult(
                    name=f"{expect.step}.observed", expected=True, actual=False, passed=False
                )
            )
            continue
        assertions.extend(evaluate_step(expect, obs))
    return drill.StepResult(
        name=f"journey_{name}",
        status=drill._step_verdict(assertions),
        assertions=assertions,
        detail=("missing steps: " + ", ".join(missing)) if missing else "",
    )


# ---------------------------------------------------------------------------
# Live collection (staging/sandbox only)
# ---------------------------------------------------------------------------
def sign_in_with_test_otp(supabase_url: str, anon_key: str, phone: str, code: str) -> str:
    """Public phone-OTP verify for a synthetic staging account (hosted test-OTP map).

    Same call a real client makes: anon key only, no service role, nothing minted by
    us. Returns the access token; callers must never print it.
    """
    import httpx

    resp = httpx.post(
        f"{supabase_url.rstrip('/')}/auth/v1/verify",
        headers={"apikey": anon_key, "Content-Type": "application/json"},
        json={"type": "sms", "phone": phone, "token": code},
        timeout=30.0,
    )
    resp.raise_for_status()
    token = resp.json().get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("sign-in returned no access token")
    return token


def pick_fresh_paid_pickup_order(
    orders_response: dict[str, Any], *, coupon: bool = False
) -> dict[str, Any] | None:
    """Newest paid, prepaid, still-`placed` pickup order from GET /account/orders.

    Plain scenarios only take orders with no discount; coupon scenarios only take an
    order that carries exactly the K2 test coupon discount.
    """
    groups = orders_response.get("groups") or []
    candidates = [
        (str(g.get("created_at", "")), order)
        for g in groups
        for order in g.get("orders") or []
        if order.get("status") == "placed"
        and order.get("paid") is True
        and order.get("payment_mode") == "prepaid"
        and order.get("fulfilment") == "pickup"
        and (
            (order.get("discount_ngwee") or 0) == COUPON_DISCOUNT_NGWEE
            if coupon
            else not order.get("discount_ngwee")
        )
    ]
    if not candidates:
        return None
    newest: dict[str, Any] = max(candidates, key=lambda c: c[0])[1]
    return newest


def provision(cfg: JourneyConfig) -> list[str]:
    """Fill tokens and the order id from synthetic staging accounts when not supplied."""
    base = cfg.base
    notes: list[str] = []
    url = (os.environ.get("DRILL_SUPABASE_URL") or os.environ.get("SUPABASE_URL", "")).strip()
    anon = (
        os.environ.get("DRILL_SUPABASE_ANON_KEY") or os.environ.get("SUPABASE_ANON_KEY", "")
    ).strip()
    for role in ("BUYER", "VENDOR"):
        have = base.buyer_token if role == "BUYER" else cfg.vendor_token
        if have:
            continue
        phone = os.environ.get(f"DRILL_{role}_PHONE", "").strip()
        code = os.environ.get(f"DRILL_{role}_OTP", "").strip()
        if not (url and anon and phone and code):
            notes.append(
                f"{role.lower()} sign-in not configured "
                f"(DRILL_SUPABASE_URL/ANON_KEY, DRILL_{role}_PHONE, DRILL_{role}_OTP)"
            )
            continue
        token = sign_in_with_test_otp(url, anon, phone, code)
        if role == "BUYER":
            base.buyer_token = token
        else:
            cfg.vendor_token = token
    if not cfg.order_id and base.buyer_token:
        api = drill.ApiDrillClient(base)
        try:
            resp = api.http.get(
                "/account/orders", headers={"Authorization": f"Bearer {base.buyer_token}"}
            )
            resp.raise_for_status()
            order = pick_fresh_paid_pickup_order(
                resp.json(), coupon=cfg.scenario.startswith("coupon_")
            )
        finally:
            api.close()
        if order is None:
            notes.append(
                "no fresh paid pickup order for the synthetic buyer "
                + ("with the K2 coupon " if cfg.scenario.startswith("coupon_") else "")
                + "(run the pay leg first)"
            )
        else:
            cfg.order_id = str(order["id"])
            base.order_id = cfg.order_id
    return notes


@dataclass
class JourneyConfig:
    base: drill.DrillConfig
    vendor_token: str
    order_id: str
    order_item_id: str
    scenario: str

    @classmethod
    def from_env(cls, base: drill.DrillConfig, scenario: str) -> JourneyConfig:
        return cls(
            base=base,
            vendor_token=os.environ.get("DRILL_VENDOR_TOKEN", "").strip(),
            order_id=base.order_id,
            order_item_id=os.environ.get("DRILL_ORDER_ITEM_ID", "").strip(),
            scenario=scenario,
        )

    def blockers(self) -> list[str]:
        out = list(self.base.live_ready()[1])
        if not self.vendor_token:
            out.append("DRILL_VENDOR_TOKEN missing")
        if not self.order_id:
            out.append("DRILL_ORDER_ID missing (a paid pickup order)")
        if self.scenario.endswith("return") and not self.order_item_id:
            out.append("DRILL_ORDER_ITEM_ID missing (return scenario)")
        if not self.base.api_base_url:
            out.append("DRILL_API_BASE_URL missing")
        return out


class JourneyApi:
    def __init__(self, cfg: JourneyConfig, api: drill.ApiDrillClient) -> None:
        self.cfg = cfg
        self.api = api

    def _vendor(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cfg.vendor_token}"}

    def _buyer(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cfg.base.buyer_token}"}

    def vendor_post(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self.api.http.post(path, headers=self._vendor(), json=body or {})
        _raise_with_body(resp)
        return cast(dict[str, Any], resp.json())

    def buyer_post(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        resp = self.api.http.post(path, headers=self._buyer(), json=body or {})
        _raise_with_body(resp)
        return cast(dict[str, Any], resp.json())

    def order_detail(self) -> dict[str, Any]:
        resp = self.api.http.get(f"/account/orders/{self.cfg.order_id}", headers=self._buyer())
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())


def _raise_with_body(resp: Any) -> None:
    """raise_for_status, but keep the API's error body (code/message only, no secrets)."""
    if resp.status_code >= 400:
        raise RuntimeError(
            f"{resp.request.method} {resp.request.url.path} -> "
            f"{resp.status_code}: {resp.text[:300]}"
        )


def _observe(
    step: str, cfg: JourneyConfig, japi: JourneyApi, ledger: drill.LedgerProbe, **extra: Any
) -> dict[str, Any]:
    detail = japi.order_detail()
    oid = cfg.order_id
    kinds = ("escrow_hold", "release_to_vendor", "commission_capture", "payout_executed")
    obs: dict[str, Any] = {
        "step": step,
        "order_status": detail.get("status"),
        "order_total_ngwee": detail.get("total_ngwee"),
        "ledger_sum_ngwee": ledger.global_sum_ngwee(),
        "kind_counts": {k: ledger.count_kind(kind=k, order_id=oid) for k in kinds},
        # Escrow postings are negative while funds are held.
        "escrow_held_ngwee": -ledger.escrow_remaining_ngwee(
            str(detail.get("checkout_group_id", "")), order_id=oid
        ),
    }
    if cfg.scenario.startswith("coupon_"):
        obs.update(_coupon_observation(detail, cfg, ledger))
    obs.update(extra)
    return obs


def _coupon_observation(
    detail: dict[str, Any], cfg: JourneyConfig, ledger: drill.LedgerProbe
) -> dict[str, Any]:
    """Coupon facts for this order (read-only SQL; the single-use probe writes nothing)."""
    oid = _uuid_literal(cfg.order_id)
    group = _uuid_literal(str(detail.get("checkout_group_id", "")))
    db = ledger.db

    def num(sql: str) -> int:
        return int(db.scalar(sql) or 0)

    def amount(kind: str, account: str, sign: int) -> int:
        return sign * num(
            "SELECT coalesce(sum(lp.amount_ngwee), 0)::text FROM public.ledger_postings lp "
            "JOIN public.ledger_transactions lt ON lt.id = lp.transaction_id "
            "JOIN public.ledger_accounts la ON la.id = lp.account_id "
            f"WHERE lt.kind = '{kind}' AND la.kind = '{account}' AND lt.order_id = '{oid}'::uuid;"
        )

    row = db.scalar(
        "SELECT concat(o.coupon_funder, '|', r.status, '|', c.uses_count, '|', c.id) "
        "FROM public.orders o "
        "LEFT JOIN public.coupon_redemptions r ON r.id = o.coupon_redemption_id "
        "LEFT JOIN public.coupons c ON c.id = r.coupon_id "
        f"WHERE o.id = '{oid}'::uuid;"
    )
    funder, status, uses, coupon_id = ((row or "|||").split("|") + [""] * 4)[:4]
    obs: dict[str, Any] = {
        "subtotal_ngwee": detail.get("subtotal_ngwee"),
        "delivery_fee_ngwee": detail.get("delivery_fee_ngwee"),
        "discount_ngwee": detail.get("discount_ngwee"),
        "coupon_funder": funder or None,
        "redemption_status": status or None,
        "coupon_uses_count": int(uses) if uses.isdigit() else None,
        "marketing_expense_ngwee": num(
            "SELECT coalesce(sum(abs(lp.amount_ngwee)), 0)::text FROM public.ledger_postings lp "
            "JOIN public.ledger_transactions lt ON lt.id = lp.transaction_id "
            "JOIN public.ledger_accounts la ON la.id = lp.account_id "
            f"WHERE la.kind = 'marketing_expense' AND (lt.order_id = '{oid}'::uuid "
            f"OR lt.checkout_group_id = '{group}'::uuid);"
        ),
        "vendor_released_ngwee": amount("release_to_vendor", "vendor_payable", -1),
        "commission_ngwee": amount("commission_capture", "commission_revenue", -1),
        "refund_ngwee": num(
            "SELECT coalesce(sum(amount_ngwee), 0)::text FROM public.refunds "
            f"WHERE order_id = '{oid}'::uuid AND status NOT IN ('failed', 'cancelled');"
        ),
        "refund_promo_return_ngwee": num(
            "SELECT coalesce(sum((breakdown ->> 'promo_return_ngwee')::bigint), 0)::text "
            f"FROM public.refunds WHERE order_id = '{oid}'::uuid "
            "AND status NOT IN ('failed', 'cancelled');"
        ),
    }
    if coupon_id:
        obs["single_use_probe"] = _single_use_probe(db, _uuid_literal(coupon_id))
    return obs


def _uuid_literal(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", value):
        raise ValueError("not a uuid")
    return value


def _single_use_probe(db: drill.PgConn, coupon_id: str) -> str:
    """Ask the real reservation function for a second use as a stranger; it must say no.

    The function checks the total limit before it writes anything, and the temp
    function's exception block rolls back whatever it might have started, so this
    never creates a redemption.
    """
    return (
        db.scalar(
            "CREATE FUNCTION pg_temp.coupon_probe(c uuid) RETURNS text LANGUAGE plpgsql AS $f$ "
            "BEGIN PERFORM public.reserve_coupon_redemption(c, gen_random_uuid(), "
            "gen_random_uuid(), 200); RETURN 'allowed'; "
            "EXCEPTION WHEN OTHERS THEN RETURN SQLERRM; END $f$; "
            f"SELECT pg_temp.coupon_probe('{coupon_id}'::uuid);"
        )
        or ""
    )


def collect_live(cfg: JourneyConfig) -> list[dict[str, Any]]:
    api = drill.ApiDrillClient(cfg.base)
    ledger = drill.LedgerProbe(drill.PgConn(cfg.base.db_url))
    japi = JourneyApi(cfg, api)
    oid = cfg.order_id
    out: list[dict[str, Any]] = []
    flow = cfg.scenario.removeprefix("coupon_")
    try:
        out.append(_observe("paid", cfg, japi, ledger))
        if flow == "cancel":
            japi.vendor_post(f"/vendor/orders/{oid}/reject", {"reason": "nightly journey cancel"})
            out.append(_observe("vendor_reject", cfg, japi, ledger))
            return out
        japi.vendor_post(f"/vendor/orders/{oid}/confirm")
        out.append(_observe("vendor_confirm", cfg, japi, ledger))
        japi.vendor_post(f"/vendor/orders/{oid}/pack")
        out.append(_observe("vendor_pack", cfg, japi, ledger))
        japi.vendor_post(f"/vendor/orders/{oid}/ready-for-pickup")
        pickup = japi.order_detail().get("pickup") or {}
        pin = str(pickup.get("pin") or "")
        out.append(
            _observe("ready_for_pickup", cfg, japi, ledger, pin_valid=bool(PIN_RE.match(pin)))
        )
        japi.vendor_post("/vendor/pickup/verify", {"order_id": oid, "pin": pin})
        del pin  # never logged or stored
        out.append(_observe("verify_pickup", cfg, japi, ledger))
        japi.buyer_post(f"/orders/{oid}/confirm-received")
        out.append(_observe("confirm_received", cfg, japi, ledger))
        if flow == "return":
            # The API requires >=1 evidence path under orders/<customer>/<order>/ (it checks the
            # prefix, not that a file exists), so an empty list is always a 400.
            customer_id = _uuid_literal(
                ledger.db.scalar(
                    "SELECT customer_id::text FROM public.orders "
                    f"WHERE id = '{_uuid_literal(oid)}'::uuid;"
                )
                or ""
            )
            evidence = [f"orders/{customer_id}/{_uuid_literal(oid)}/drill-return-evidence.jpg"]
            sub = japi.buyer_post(
                "/returns",
                {"order_item_id": cfg.order_item_id, "lane": 1, "evidence_paths": evidence},
            )
            out.append(_observe("return_submitted", cfg, japi, ledger))
            resp = japi.vendor_post(f"/returns/{sub['id']}/respond", {"action": "accept"})
            out.append(
                _observe("return_accepted", cfg, japi, ledger, refund_id=resp.get("refund_id"))
            )
            return out
        api.release_tick()
        out.append(_observe("release", cfg, japi, ledger))
        if cfg.scenario.startswith("coupon_"):
            return out
        api.payouts_tick()
        vendor_id = str(japi.order_detail().get("vendor_id", "")).replace("'", "")
        latest = ledger.db.scalar(
            "SELECT status FROM public.payouts "
            f"WHERE vendor_id = '{vendor_id}'::uuid ORDER BY created_at DESC LIMIT 1;"
        )
        out.append(_observe("payout", cfg, japi, ledger, payout_status=latest))
        return out
    finally:
        api.close()


# ---------------------------------------------------------------------------
def _scenario_names(choice: str) -> list[str]:
    if choice == "all":
        return [n for n in SCENARIOS if not n.startswith("coupon_")]
    if choice == "coupon-all":
        return [n for n in SCENARIOS if n.startswith("coupon_")]
    return [choice]


def run(args: argparse.Namespace) -> dict[str, Any]:
    started = datetime.now(UTC).isoformat()
    steps: list[drill.StepResult] = []
    blockers: list[str] = []
    scenarios = _scenario_names(args.scenario)
    if args.mode == "cassette":
        cassette = json.loads(Path(args.cassette or DEFAULT_CASSETTE).read_text(encoding="utf-8"))
        for name in scenarios:
            steps.append(evaluate_scenario(name, cassette["scenarios"][name]))
    else:
        base = drill.DrillConfig.from_env(
            mode=drill.RunMode.LIVE,
            args=argparse.Namespace(
                acceptance_evidence=None, cassette=None, report=None, skip_release=False
            ),
        )
        for name in scenarios:
            cfg = JourneyConfig.from_env(base, name)
            found = provision(cfg) + cfg.blockers()
            if found:
                blockers.extend(f"{name}: {b}" for b in found)
                continue
            for guard in drill._assert_sandbox_only(base):
                blockers.append(f"{name}: {guard}")
            if blockers:
                continue
            t0 = time.monotonic()
            result = evaluate_scenario(name, collect_live(cfg))
            result.duration_ms = int((time.monotonic() - t0) * 1000)
            steps.append(result)
    failed = [s for s in steps if s.status == drill.StepStatus.FAIL]
    verdict = "FAIL" if failed else ("BLOCKED_EXTERNAL" if blockers or not steps else "PASS")
    return {
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "mode": args.mode,
        "verdict": verdict,
        "blockers": blockers,
        "scenarios": [
            {
                "name": s.name,
                "status": s.status.value,
                "duration_ms": s.duration_ms,
                "assertions": [a.__dict__ for a in s.assertions],
            }
            for s in steps
        ],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Nightly staging money journey")
    p.add_argument("--mode", choices=["cassette", "live"], default="cassette")
    p.add_argument("--scenario", choices=[*SCENARIOS, "all", "coupon-all"], default="all")
    p.add_argument("--cassette")
    p.add_argument("--report")
    args = p.parse_args(argv)
    report = run(args)
    text = json.dumps(report, indent=2) + "\n"
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(text, encoding="utf-8")
    print(f"VERDICT: {report['verdict']}  MODE: {report['mode']}")
    for s in report["scenarios"]:
        print(f"  {s['name']}: {s['status']}")
    for b in report["blockers"]:
        print(f"  blocked: {b}")
    return {"PASS": 0, "BLOCKED_EXTERNAL": 2}.get(report["verdict"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
