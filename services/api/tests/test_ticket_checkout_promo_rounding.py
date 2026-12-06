"""#1244: promo rounding and zero-price guard in add_ticket_to_checkout (DB-free)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from app.errors import AppError
from app.services.tickets import purchase as p

U = "11111111-1111-1111-1111-111111111111"


def _run(*, price: int, qty: int, discount: int) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    ctx = {
        "event": {"id": U, "platform_fee_payer": "buyer", "visibility": "public"},
        "ticket_type": {"kind": "paid", "price_ngwee": price, "name": "GA"},
        "organiser_vendor_id": U,
    }

    def spine(**kw: Any) -> tuple[str, str, str]:
        seen["spine"] = kw
        return (U, U, U)

    with (
        patch.object(p, "_load_ticket_context", return_value=ctx),
        patch.object(p, "_require_private_event_access"),
        patch.object(p, "_validate_attendee_names", return_value=None),
        patch.object(p, "_load_price_tiers", return_value=[]),
        patch.object(p, "resolve_promo_discount", return_value=(discount, U, "CODE")),
        patch.object(p, "_insert_checkout_spine", side_effect=spine),
        patch.object(p, "record_promo_redemption", side_effect=lambda **kw: seen.update(promo=kw)),
        patch.object(p, "claim_ticket_or_raise", return_value=SimpleNamespace(ticket_ids=[])),
        patch.object(p, "_update_commission_snapshot"),
    ):
        result = p.add_ticket_to_checkout(
            SimpleNamespace(client=object()),
            customer_id=U,
            instance_id=U,
            ticket_type_id=U,
            qty=qty,
            promo_code="CODE",
        )
    seen["result"] = result
    return seen


def test_indivisible_discount_is_folded_so_all_amounts_agree() -> None:
    # 3 x 10_001 = 30_003; promo 1_000 leaves 29_003 -> unit 9_667 (floor), charged 29_001.
    seen = _run(price=10_001, qty=3, discount=1_000)
    spine = seen["spine"]
    assert spine["unit_price_ngwee"] == 9_667
    assert spine["gmv_amount_ngwee"] == 29_001 == 3 * spine["unit_price_ngwee"]
    assert seen["promo"]["discount_ngwee"] == 30_003 - 29_001
    assert seen["result"].subtotal_ngwee == 29_001


def test_divisible_discount_unchanged() -> None:
    seen = _run(price=10_000, qty=2, discount=2_000)
    assert seen["spine"]["unit_price_ngwee"] == 9_000
    assert seen["promo"]["discount_ngwee"] == 2_000


def test_full_discount_rejected_before_any_insert() -> None:
    with pytest.raises(AppError) as exc:
        _run(price=10_000, qty=2, discount=20_000)
    assert exc.value.http_status == 422
    assert exc.value.code == "promo_not_applicable"


def test_discount_leaving_less_than_one_ngwee_per_ticket_rejected() -> None:
    with pytest.raises(AppError):
        _run(price=10_000, qty=3, discount=29_999)
