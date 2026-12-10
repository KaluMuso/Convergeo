"""Network-from-prefix table shared by checkout, retry and the payout form."""

from __future__ import annotations

import pytest
from app.services.payments.network import network_for_msisdn, rail_matches_number


@pytest.mark.parametrize(
    ("number", "network"),
    [
        ("0961234567", "mtn"),
        ("+260761234567", "mtn"),
        ("260771234567", "airtel"),
        ("0971715270", "airtel"),
        ("971715270", "airtel"),
        ("0951234567", "zamtel"),
        ("0981234567", None),
        ("", None),
    ],
)
def test_network_for_msisdn(number: str, network: str | None) -> None:
    assert network_for_msisdn(number) == network


def test_rail_matches_number_only_blocks_known_mismatch() -> None:
    assert rail_matches_number("0971715270", "airtel") is True
    assert rail_matches_number("0971715270", "mtn") is False
    assert rail_matches_number("0951234567", "zamtel") is True
    assert rail_matches_number("0951234567", "mtn") is False
    assert rail_matches_number("0981234567", "mtn") is True
