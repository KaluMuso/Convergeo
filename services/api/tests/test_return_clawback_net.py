"""Post-release change-of-mind return: the shop gives back its NET, Convergeo its commission."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.commissions.engine import commission_for_refunded_item
from app.services.ledger.templates import clawback
from app.services.refunds import execute
from app.services.returns.lane2 import _assert_no_live_return_for_item

SNAPSHOT = {
    "lines": [
        {"listing_id": "L1", "category_key": "a", "rate_bps": 1000, "line_total_ngwee": 10_000},
        {"listing_id": "L2", "category_key": "b", "rate_bps": 500, "line_total_ngwee": 20_000},
    ]
}


def _by_account(legs: tuple[Any, ...]) -> dict[str, int]:
    out: dict[str, int] = {}
    for leg in legs:
        out[leg.account.kind] = out.get(leg.account.kind, 0) + leg.amount_ngwee
    return out


def test_clawback_takes_only_the_net_from_the_shop_and_commission_from_convergeo() -> None:
    result = clawback(clawback_ngwee=10_000, vendor_id="v", commission_return_ngwee=1_000)
    got = _by_account(result.legs)
    assert got["vendor_payable"] == 9_000  # the net the shop was paid
    assert got["commission_revenue"] == 1_000  # Convergeo refunds its own commission
    assert got["platform_cash"] == -10_000
    assert sum(leg.amount_ngwee for leg in result.legs) == 0


def test_clawback_without_commission_return_is_unchanged() -> None:
    got = _by_account(clawback(clawback_ngwee=10_000, vendor_id="v").legs)
    assert got == {"vendor_payable": 10_000, "platform_cash": -10_000}


def test_commission_return_cannot_exceed_the_clawback() -> None:
    with pytest.raises(ValueError):
        clawback(clawback_ngwee=1_000, vendor_id="v", commission_return_ngwee=1_001)


def test_commission_for_the_refunded_item_uses_that_listings_rate() -> None:
    assert commission_for_refunded_item(SNAPSHOT, item_ngwee=10_000, listing_id="L1") == 1_000
    assert commission_for_refunded_item(SNAPSHOT, item_ngwee=20_000, listing_id="L2") == 1_000


def test_commission_falls_back_to_the_blended_rate_and_is_zero_for_a_free_commission() -> None:
    # blended = (1000 + 1000) / 30000 on 10_000 -> 666
    assert commission_for_refunded_item(SNAPSHOT, item_ngwee=10_000) == 666
    assert commission_for_refunded_item({}, item_ngwee=10_000) == 0
    zero = {"lines": [{"listing_id": "L", "rate_bps": 0, "line_total_ngwee": 5_000}]}
    assert commission_for_refunded_item(zero, item_ngwee=5_000, listing_id="L") == 0


def test_post_release_clawback_posts_the_commission_split() -> None:
    with patch.object(execute, "post_transaction") as post:
        post.return_value = MagicMock(id="t1")
        execute._post_post_release_clawback(
            refund_id="r",
            ledger_key_base="k",
            order_id="o",
            vendor_id="v",
            clawback_ngwee=10_000,
            commission_return_ngwee=1_000,
        )
    assert post.call_args.kwargs["commission_return_ngwee"] == 1_000
    assert post.call_args.kwargs["clawback_ngwee"] == 10_000


def _client(statuses: list[str]) -> MagicMock:
    client = MagicMock()
    rows = [{"id": str(i), "status": s} for i, s in enumerate(statuses)]
    client.client.table.return_value.select.return_value.eq.return_value.execute.return_value = (
        MagicMock(data=rows)
    )
    return client


@pytest.mark.parametrize("status", ["requested", "approved", "awaiting_hand_refund", "completed"])
def test_a_second_return_for_the_same_item_is_refused(status: str) -> None:
    with pytest.raises(AppError) as exc:
        _assert_no_live_return_for_item(_client([status]), order_item_id="i")
    assert (exc.value.code, exc.value.http_status) == ("return_already_filed", 409)


def test_a_rejected_return_does_not_block_a_new_one() -> None:
    _assert_no_live_return_for_item(_client(["rejected"]), order_item_id="i")
    _assert_no_live_return_for_item(_client([]), order_item_id="i")


def _release_client() -> MagicMock:
    return MagicMock()


def test_a_return_whose_refund_never_started_is_released_for_retry() -> None:
    from app.services.returns import lane2

    client = _release_client()
    with patch("app.services.refunds.execute._latest_refund_row", return_value=None):
        lane2._release_return_without_refund(client, return_id="r1")
    update = client.client.table.return_value.update
    update.assert_called_once_with({"status": "rejected"})


def test_a_return_that_already_has_a_refund_row_keeps_owning_the_item() -> None:
    from app.services.returns import lane2

    client = _release_client()
    with patch("app.services.refunds.execute._latest_refund_row", return_value={"id": "f"}):
        lane2._release_return_without_refund(client, return_id="r1")
    client.client.table.return_value.update.assert_not_called()


def test_a_failed_refund_releases_the_return() -> None:
    from app.services.returns import lane2

    with (
        patch.object(lane2, "execute_refund", side_effect=AppError("x", "boom", 503)),
        patch.object(lane2, "_release_return_without_refund") as release,
        pytest.raises(AppError),
    ):
        lane2._execute_refund_or_release(MagicMock(), return_id="r1", order_id="o")
    release.assert_called_once()
