"""Zambian public holidays, so no delivery or dispatch is promised on a day nobody works.

Rules (Public Holidays Act): fixed dates, Easter-based dates, and first-Monday dates.
A fixed holiday that falls on a Sunday is observed on the Monday after; if that Monday is
already a holiday (Easter Monday, say) it moves to the next free working day, the later date,
so nothing is promised too early. 29 December counts from 2026 and 18 October is an ordinary
working day from 2026. The web app
mirrors this list in ``packages/config/src/zambia-holidays.ts``; both test files assert
the same 2026 and 2027 dates, so change them together.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from typing import Final

#: (month, day, name, from_year, until_year) holidays on a fixed date.
_FIXED: Final[tuple[tuple[int, int, str, int | None, int | None], ...]] = (
    (1, 1, "New Year's Day", None, None),
    (3, 8, "International Women's Day", None, None),
    (3, 12, "Youth Day", None, None),
    (4, 28, "Kenneth Kaunda Day", None, None),
    (5, 1, "Labour Day", None, None),
    (5, 25, "Africa Freedom Day", None, None),
    (10, 18, "National Day of Prayer", None, 2025),
    (10, 24, "Independence Day", None, None),
    (12, 25, "Christmas Day", None, None),
    (12, 29, "National Day of Prayer and Christian Heritage", 2026, None),
)


def easter_sunday(year: int) -> date:
    """Western Easter (anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _first_monday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(7 - first.weekday()) % 7)


@lru_cache(maxsize=32)
def public_holidays(year: int) -> frozenset[date]:
    days: set[date] = set()
    easter = easter_sunday(year)
    days.update(
        {easter - timedelta(days=2), easter - timedelta(days=1), easter + timedelta(days=1)}
    )
    heroes = _first_monday(year, 7)
    days.update({heroes, heroes + timedelta(days=1)})  # Heroes' Day and Unity Day
    days.add(_first_monday(year, 8))  # Farmers' Day
    for month, day, _name, from_year, until_year in _FIXED:
        if (from_year is not None and year < from_year) or (
            until_year is not None and year > until_year
        ):
            continue
        holiday = date(year, month, day)
        if holiday.weekday() == 6:
            holiday += timedelta(days=1)
            while holiday in days or holiday.weekday() == 6:
                holiday += timedelta(days=1)
        days.add(holiday)
    return frozenset(days)


def is_public_holiday(day: date) -> bool:
    return day in public_holidays(day.year)
