"""Money-path sweep: pay-at-door / COD keys, fail-closed config and posting-leg maths (no DB)."""

from __future__ import annotations

import pytest
from app.services.db import SqlResult
from app.services.payments import cod, door


def _sql(monkeypatch: pytest.MonkeyPatch, result: SqlResult) -> list[str]:
    seen: list[str] = []

    def fake(script: str) -> SqlResult:
        seen.append(script)
        return result

    monkeypatch.setattr(door, "run_sql_script", fake)
    return seen


# --- idempotency keys --------------------------------------------------------


def test_cash_and_door_share_one_collection_key_per_order() -> None:
    """Cash COD and mobile-money door collection must never both settle one order."""
    assert door.collection_idempotency_key("o1") == cod.collection_idempotency_key("o1")
    assert door.collection_idempotency_key("o1") == "cod-collect-o1"
    assert door.collection_idempotency_key("o1") != door.collection_idempotency_key("o2")


def test_door_exception_key_is_per_attempt_and_distinct_from_collection() -> None:
    assert door.exception_idempotency_key("a1") == "door-exception-a1"
    assert door.exception_idempotency_key("a1") != door.exception_idempotency_key("a2")
    assert not door.exception_idempotency_key("a1").startswith("cod-collect-")


def test_cod_keys_are_distinct_per_stage() -> None:
    keys = {
        cod.receivable_idempotency_key("o"),
        cod.collection_idempotency_key("o"),
        cod.reversal_idempotency_key("o"),
    }
    assert len(keys) == 3


# --- pay-at-door kill switch fails closed -----------------------------------


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (SqlResult(ok=True, rows=["t"]), True),
        (SqlResult(ok=True, rows=["true"]), True),
        (SqlResult(ok=True, rows=["TRUE"]), True),
        (SqlResult(ok=True, rows=["f"]), False),
        (SqlResult(ok=True, rows=["false"]), False),
        (SqlResult(ok=True, rows=[]), False),
        (SqlResult(ok=False, rows=["t"], error="db down"), False),
    ],
)
def test_pay_at_door_flag_fails_closed(
    monkeypatch: pytest.MonkeyPatch, result: SqlResult, expected: bool
) -> None:
    _sql(monkeypatch, result)
    assert door.is_pay_at_door_enabled() is expected


def test_require_pay_at_door_raises_when_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _sql(monkeypatch, SqlResult(ok=True, rows=["f"]))
    with pytest.raises(door.DoorPaymentError) as exc:
        door.require_pay_at_door_enabled()
    assert exc.value.code == "door_payment_disabled"
    _sql(monkeypatch, SqlResult(ok=True, rows=["t"]))
    door.require_pay_at_door_enabled()


# --- config parsing and floors ----------------------------------------------


@pytest.mark.parametrize(
    ("rows", "ok", "expected"),
    [
        (["5"], True, 5),
        (['"7"'], True, 7),
        (["-3"], True, 9),
        (["abc"], True, 9),
        ([], True, 9),
        (["5"], False, 9),
    ],
)
def test_config_int_default_on_bad_values(
    monkeypatch: pytest.MonkeyPatch, rows: list[str], ok: bool, expected: int
) -> None:
    _sql(monkeypatch, SqlResult(ok=ok, rows=rows, error=None if ok else "x"))
    assert door._config_int("k", 9) == expected


def test_attempt_limits_have_safe_floors(monkeypatch: pytest.MonkeyPatch) -> None:
    _sql(monkeypatch, SqlResult(ok=True, rows=["0"]))
    assert door.max_attempts() == 1  # never zero attempts allowed to loop/skip
    assert door.attempt_ttl_seconds() == 30  # never a sub-30s USSD window
    assert door.cash_grace_seconds() == 0


def test_cash_cap_uses_config_then_default(monkeypatch: pytest.MonkeyPatch) -> None:
    _sql(monkeypatch, SqlResult(ok=True, rows=["50000"]))
    assert door.cash_cap_ngwee() == 50_000
    _sql(monkeypatch, SqlResult(ok=False, rows=[], error="x"))
    assert door.cash_cap_ngwee() == door.DEFAULT_COD_CAP_NGWEE


# --- phone normalisation -----------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ["0961234567", "+260961234567", "260961234567", "096 123 4567", "+260 96-123-4567"],
)
def test_normalize_phone_accepts_local_and_international(raw: str) -> None:
    assert door.normalize_phone(raw) == "+260961234567"


@pytest.mark.parametrize("raw", ["", "123", "0961", "+2609612345678901", "abc", "+44 7700 900123"])
def test_normalize_phone_rejects_non_zambian(raw: str) -> None:
    with pytest.raises(door.DoorPaymentError) as exc:
        door.normalize_phone(raw)
    assert exc.value.code == "door_payment_invalid_phone"
    assert exc.value.http_status == 422


def test_is_door_reference_rejects_non_strings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(door, "load_attempt_by_reference", lambda _r: pytest.fail("no lookup"))
    for bad in (None, 5, b"x", ["a"]):
        assert door.is_door_reference(bad) is False


# --- COD collection legs -----------------------------------------------------


def _legs(**kw: int | str) -> tuple[tuple[str, str | None, int], ...]:
    args: dict[str, int | str] = {
        "collectable_ngwee": 100_000,
        "commission_bps": 800,
        "vendor_id": "v",
        "delivery_fee_ngwee": 0,
    }
    return cod.expected_collection_posting_legs(**{**args, **kw})  # type: ignore[arg-type]


@pytest.mark.parametrize("fee", [0, 1, 50])
@pytest.mark.parametrize("collectable", [100, 99_999, 100_000, 1_234_567])
def test_cod_collection_legs_always_balance(collectable: int, fee: int) -> None:
    legs = _legs(collectable_ngwee=collectable, delivery_fee_ngwee=fee)
    assert sum(amount for _, _, amount in legs) == 0


def test_cod_delivery_fee_is_platform_revenue_not_vendor_net() -> None:
    legs = _legs(collectable_ngwee=101_500, delivery_fee_ngwee=1_500)
    by_kind: dict[str, int] = {}
    for kind, _vendor, amount in legs:
        by_kind[kind] = by_kind.get(kind, 0) + amount
    assert by_kind["delivery_revenue"] == -1_500
    assert by_kind["commission_revenue"] == -8_000  # 8% of items only (100_000)
    assert by_kind["vendor_payable"] == -92_000  # items - commission
    assert by_kind["platform_cash"] == 101_500
    assert by_kind["cod_receivable"] == -101_500


def test_cod_vendor_legs_carry_the_vendor_id_and_platform_legs_do_not() -> None:
    for kind, vendor, _ in _legs():
        if kind in {"cod_receivable", "vendor_payable"}:
            assert vendor == "v"
        else:
            assert vendor is None


def test_cod_no_delivery_legs_when_fee_is_zero() -> None:
    assert "delivery_revenue" not in {k for k, _, _ in _legs()}
