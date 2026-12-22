"""Country defaults (design: docs/plan/internationalisation.md).

Zambia is the only enabled country. This module is a seam only: values here must
match the behaviour hard-coded elsewhere, and callers may adopt it gradually.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class CountryDefaults:
    code: str
    currency: str
    minor_unit_name: str
    minor_units_per_major: int
    calling_code: str
    mobile_digits_regex: str


ZAMBIA: Final = CountryDefaults(
    code="ZM",
    currency="ZMW",
    minor_unit_name="ngwee",
    minor_units_per_major=100,
    calling_code="260",
    mobile_digits_regex=r"^260[79][5-7]\d{7}$",
)

_ENABLED: Final[dict[str, CountryDefaults]] = {ZAMBIA.code: ZAMBIA}


def get_country(code: str) -> CountryDefaults:
    """Return an enabled country's defaults or raise KeyError."""
    return _ENABLED[code.upper()]
