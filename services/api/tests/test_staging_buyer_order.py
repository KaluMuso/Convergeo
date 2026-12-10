"""Pure tests for the staging buyer-only order script (no network, no database)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

DRILLS = Path(__file__).resolve().parents[3] / "scripts" / "drills"
sys.path.insert(0, str(DRILLS))
_spec = importlib.util.spec_from_file_location(
    "staging_buyer_order", DRILLS / "staging_buyer_order.py"
)
assert _spec and _spec.loader
sbo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sbo)

GOOD = "2dbe5c4f-5752-48f4-b335-a9a16d07b7db"


def test_parse_listing_ok() -> None:
    assert sbo.parse_listing(f"{GOOD}|25000|{GOOD}|3") == (GOOD, 25000, GOOD, 3)


@pytest.mark.parametrize("row", [None, "", f"{GOOD}|25000||0", f"{GOOD}|25000|{GOOD}|0"])
def test_parse_listing_blocks_unorderable(row: str | None) -> None:
    with pytest.raises(RuntimeError):
        sbo.parse_listing(row)


def test_sql_builders_reject_non_uuid() -> None:
    for fn in (sbo.listing_lookup_sql, sbo.ledger_readout_sql, sbo.buyer_seed_sql):
        with pytest.raises(ValueError):
            fn("x'; DROP TABLE orders;--")


def test_buyer_seed_touches_only_the_drill_buyer() -> None:
    sql = sbo.buyer_seed_sql(GOOD)
    assert "vendors" not in sql and "vendor_listings" not in sql
    assert "DELETE" not in sql.upper()


def test_guards_refuse_prod_and_unknown_api(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in list(sbo.os.environ):
        if k.startswith(("SUPABASE_", "DRILL_", "LENCO_", "INTERNAL_")):
            monkeypatch.delenv(k)
    monkeypatch.setenv("SUPABASE_URL", "https://dpadrlxukcjbewpqympu.supabase.co")
    monkeypatch.setenv("DRILL_API_BASE_URL", "https://api.vergeo5.com")
    assert sbo.main(["place", "--listing-id", GOOD]) == 2
    assert sbo.main(["finish", "--order-id", GOOD]) == 2


def test_finish_refuses_another_customers_order() -> None:
    other = "11111111-1111-4111-8111-111111111111"
    for owner in (None, "", other):
        with pytest.raises(sbo.leg.GuardError):
            sbo.require_drill_buyer_order(owner, GOOD)
    sbo.require_drill_buyer_order(GOOD, GOOD)  # the DRILL buyer's own order passes


def test_clear_cart_removes_every_product_and_ticket_line() -> None:
    cart = {
        "items": [{"listing_id": "l1"}, {"listing_id": "l2"}],
        "ticket_lines": [{"id": "t1"}],
    }
    assert sbo.clear_cart_actions(cart) == [
        ("DELETE", "/cart/items/l1"),
        ("DELETE", "/cart/items/l2"),
        ("DELETE", "/cart/tickets/t1"),
    ]
    assert sbo.clear_cart_actions({}) == []
