# ruff: noqa: F811
"""Real-Postgres proof for the quantity-1, two-buyer race (CI real-stack job).

Skipped where Postgres is unreachable. See test_money_sweep_qty1_two_buyers.py
for the Postgres-free half and what each half proves.
"""

from __future__ import annotations

import concurrent.futures
import uuid

from app.services.stock.claim import claim_reservation
from tests.rls.conftest import PgConn
from tests.test_reservations import (  # noqa: F401  (fixtures + helpers)
    _insert_checkout_group,
    _insert_tracked_listing,
    _reservation_count,
    _stock_qty,
    db,
    db_url_env,
)


class TestQty1Race:
    def test_many_buyers_one_unit_exactly_one_reservation(self, db: PgConn) -> None:
        listing = str(uuid.uuid4())
        buyers = 8
        groups = [str(uuid.uuid4()) for _ in range(buyers)]
        _insert_tracked_listing(db, listing_id=listing, stock_qty=1)
        for group in groups:
            _insert_checkout_group(db, group)

        with concurrent.futures.ThreadPoolExecutor(max_workers=buyers) as pool:
            futures = [
                pool.submit(
                    claim_reservation,
                    listing_id=listing,
                    checkout_group_id=group,
                    qty=1,
                    ttl_minutes=15,
                )
                for group in groups
            ]
            results = [f.result() for f in futures]

        assert sum(r.claimed for r in results) == 1
        assert _stock_qty(db, listing) == 0
        assert _reservation_count(db, listing) == 1

    def test_mixed_quantities_never_oversell(self, db: PgConn) -> None:
        listing = str(uuid.uuid4())
        wants = [2, 2, 1, 1, 3]  # 9 units wanted, 3 in stock
        groups = [str(uuid.uuid4()) for _ in wants]
        _insert_tracked_listing(db, listing_id=listing, stock_qty=3)
        for group in groups:
            _insert_checkout_group(db, group)

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(wants)) as pool:
            futures = [
                pool.submit(
                    claim_reservation,
                    listing_id=listing,
                    checkout_group_id=group,
                    qty=qty,
                    ttl_minutes=15,
                )
                for group, qty in zip(groups, wants, strict=True)
            ]
            results = [f.result() for f in futures]

        taken = sum(r.qty for r in results if r.claimed)
        assert taken <= 3
        assert _stock_qty(db, listing) == 3 - taken >= 0
