"""Two buyers, one unit: exactly one reservation wins, stock never goes negative.

Two layers, deliberately separate:

* Postgres-free (runs everywhere): a fake SQL seam that models the documented
  contract of ``public.claim_stock_reservation`` (atomic conditional decrement,
  NULL = rejection, 0 remaining = a successful last-item claim). It proves the
  PYTHON side: ``claim_reservation`` maps the contract correctly under real
  thread concurrency, so the last unit is never read as "rejected" and a
  rejected buyer is never read as "claimed".
* DB-fixture (``test_money_sweep_qty1_two_buyers_db.py``): runs only where Postgres exists
  (CI real-stack). It proves the SQL authority itself: row lock + conditional
  UPDATE, so one of N racing buyers gets the unit and stock_qty stays >= 0.
"""

from __future__ import annotations

import concurrent.futures
import re
import threading
import uuid
from typing import Any

import pytest
from app.services.db import SqlResult
from app.services.stock import claim as claim_mod
from app.services.stock.claim import claim_reservation

_CLAIM_RE = re.compile(r"claim_stock_reservation\(\s*'([^']+)'::uuid, '([^']+)'::uuid, (\d+),")


class FakeStockDb:
    """Models claim_stock_reservation's observable contract, under one lock."""

    def __init__(self, stock: int) -> None:
        self.stock = stock
        self.reservations: dict[str, int] = {}
        self.lock = threading.Lock()
        self.min_seen = stock

    def run(self, script: str) -> SqlResult:
        if "FROM public.vendor_listings WHERE id" in script:
            return SqlResult(ok=True, rows=["tracked|A|stock"])
        match = _CLAIM_RE.search(script)
        assert match, script
        _, group, qty_text = match.groups()
        qty = int(qty_text)
        with self.lock:  # row lock + conditional UPDATE ... WHERE stock_qty >= qty
            if group in self.reservations:  # replay: identity bound, no 2nd decrement
                return SqlResult(ok=True, rows=[str(self.stock)])
            if self.stock < qty:
                return SqlResult(ok=True, rows=[])  # NULL filtered => no rows
            self.stock -= qty
            self.min_seen = min(self.min_seen, self.stock)
            self.reservations[group] = qty
            return SqlResult(ok=True, rows=[str(self.stock)])


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeStockDb:
    state = FakeStockDb(stock=1)
    monkeypatch.setattr(claim_mod, "run_sql_script", state.run)
    monkeypatch.setattr("app.services.inventory.location_stock.is_branch_tracked", lambda _l: False)
    return state


def _claim(listing: str, qty: int = 1) -> Any:
    return claim_reservation(
        listing_id=listing,
        checkout_group_id=str(uuid.uuid4()),
        qty=qty,
        ttl_minutes=15,
    )


def test_last_unit_claim_is_success_not_rejection(fake: FakeStockDb) -> None:
    result = _claim(str(uuid.uuid4()))
    assert result.claimed is True
    assert result.remaining_stock_qty == 0  # zero remaining is a win, not a miss
    assert fake.stock == 0


def test_second_buyer_after_last_unit_is_rejected_cleanly(fake: FakeStockDb) -> None:
    listing = str(uuid.uuid4())
    first, second = _claim(listing), _claim(listing)
    assert (first.claimed, second.claimed) == (True, False)
    assert second.skipped is False
    assert second.remaining_stock_qty is None
    assert fake.stock == 0 and len(fake.reservations) == 1


@pytest.mark.parametrize("buyers", [2, 5, 20])
def test_racing_buyers_exactly_one_wins_stock_never_negative(
    fake: FakeStockDb, buyers: int
) -> None:
    listing = str(uuid.uuid4())
    barrier = threading.Barrier(buyers)

    def buy() -> Any:
        barrier.wait()
        return _claim(listing)

    with concurrent.futures.ThreadPoolExecutor(max_workers=buyers) as pool:
        results = [f.result() for f in [pool.submit(buy) for _ in range(buyers)]]

    assert sum(r.claimed for r in results) == 1
    assert fake.stock == 0 and fake.min_seen == 0
    assert len(fake.reservations) == 1


def test_oversized_request_rejected_without_touching_stock(fake: FakeStockDb) -> None:
    result = _claim(str(uuid.uuid4()), qty=2)
    assert result.claimed is False
    assert fake.stock == 1 and fake.reservations == {}


def test_rejection_never_raises_so_checkout_can_map_it_to_a_stock_error(
    fake: FakeStockDb,
) -> None:
    listing = str(uuid.uuid4())
    _claim(listing)
    loser = _claim(listing)  # must return claimed=False (checkout turns it into 409)
    assert loser.claimed is False and loser.skipped is False


def test_sql_error_is_loud_not_a_silent_claim(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(script: str) -> SqlResult:
        if "FROM public.vendor_listings WHERE id" in script:
            return SqlResult(ok=True, rows=["tracked|A|stock"])
        return SqlResult(ok=False, rows=[], error="deadlock detected")

    monkeypatch.setattr(claim_mod, "run_sql_script", run)
    monkeypatch.setattr("app.services.inventory.location_stock.is_branch_tracked", lambda _l: False)
    with pytest.raises(RuntimeError, match="claim_reservation failed"):
        _claim(str(uuid.uuid4()))
