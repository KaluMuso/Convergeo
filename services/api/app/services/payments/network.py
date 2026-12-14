"""Zambian mobile-money network from the number prefix.

096/076 MTN, 097/077 Airtel, 095 Zamtel. The web apps use the same table
(``packages/config/src/zambia-network.ts``) to auto-select the network; the API is
the authority and rejects a mismatch so a prompt is never pushed to the wrong
operator (it would sit unanswered while the attempt stays in flight).
"""

from __future__ import annotations

from typing import Literal

Network = Literal["mtn", "airtel", "zamtel"]

_PREFIX_TO_NETWORK: dict[str, Network] = {
    "96": "mtn",
    "76": "mtn",
    "97": "airtel",
    "77": "airtel",
    "95": "zamtel",
}


def network_for_msisdn(value: str) -> Network | None:
    """Network for a number in any entry style, or None when the prefix is unknown."""
    digits = "".join(ch for ch in value if ch.isdigit())
    if digits.startswith("260"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    return _PREFIX_TO_NETWORK.get(digits[:2])


def rail_matches_number(value: str, rail: str) -> bool:
    """False only when the number's network is known and differs from ``rail``."""
    detected = network_for_msisdn(value)
    return detected is None or detected == rail


# Zamtel prefixes: 95 and 75 per the ITU Zambia numbering table (ZICTA contact); 55 per secondary
# sources only (unconfirmed). Used to keep Zamtel payout numbers off non-Zamtel rails and behind
# the payout_zamtel_enabled flag. Other 05x prefixes (056/057) are deliberately NOT blocked.
_ZAMTEL_PREFIXES = frozenset({"95", "55", "75"})


def _national_prefix(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if digits.startswith("00"):  # international dial prefix: 00260..., 0260... after a typo
        digits = digits[2:]
    if digits.startswith("260"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    return digits[:2]


def is_zamtel_number(value: str) -> bool:
    """True for any Zamtel prefix, including ones the collection table does not know."""
    return _national_prefix(value) in _ZAMTEL_PREFIXES
