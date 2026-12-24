"""Public holidays: no delivery is promised on a day nobody works (Postgres-free)."""

from __future__ import annotations

from datetime import date, datetime, time

import pytest
from app.services.logistics import area_pricing as ap
from app.services.logistics.zambia_holidays import is_public_holiday, public_holidays

# Mirrored in apps/customer/lib/zambia-holidays.test.ts: change both together.
HOLIDAYS_2026 = [
    "2026-01-01", "2026-03-09", "2026-03-12", "2026-04-03", "2026-04-04", "2026-04-06",
    "2026-04-28", "2026-05-01", "2026-05-25", "2026-07-06", "2026-07-07", "2026-08-03",
    "2026-10-24", "2026-12-25", "2026-12-29",
]  # fmt: skip
HOLIDAYS_2027 = [
    "2027-01-01", "2027-03-08", "2027-03-12", "2027-03-26", "2027-03-27", "2027-03-29",
    "2027-04-28", "2027-05-01", "2027-05-25", "2027-07-05", "2027-07-06", "2027-08-02",
    "2027-10-25", "2027-12-25", "2027-12-29",
]  # fmt: skip


def lusaka(y: int, m: int, d: int, hh: int, mm: int) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=ap.LUSAKA_TZ)


def test_holiday_list_matches_the_web_mirror() -> None:
    assert sorted(d.isoformat() for d in public_holidays(2026)) == HOLIDAYS_2026
    assert sorted(d.isoformat() for d in public_holidays(2027)) == HOLIDAYS_2027


def test_sunday_holiday_moves_to_monday() -> None:
    assert date(2027, 10, 24).weekday() == 6  # Independence Day falls on a Sunday
    assert is_public_holiday(date(2027, 10, 25))
    assert not is_public_holiday(date(2027, 10, 24))


def test_29_december_from_2026_and_18_october_working_day_from_2026() -> None:
    assert is_public_holiday(date(2026, 12, 29))
    assert not is_public_holiday(date(2025, 12, 29))
    assert date(2030, 12, 29).weekday() == 6
    assert not is_public_holiday(date(2030, 12, 29))
    assert is_public_holiday(date(2030, 12, 30))  # Sunday holiday: Monday off
    assert is_public_holiday(date(2025, 10, 18))
    for day in (date(2026, 10, 18), date(2026, 10, 19), date(2027, 10, 18), date(2028, 10, 18)):
        assert not is_public_holiday(day)


def test_sunday_holiday_on_a_holiday_monday_takes_the_later_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Pretend a fixed holiday falls on Sunday 28 March 2027; Monday 29 March is Easter Monday.
    from app.services.logistics import zambia_holidays as zh

    monkeypatch.setattr(zh, "_FIXED", ((3, 28, "Test day", None, None),))
    zh.public_holidays.cache_clear()
    try:
        days = zh.public_holidays(2027)
        assert date(2027, 3, 29) in days  # Easter Monday
        assert date(2027, 3, 30) in days  # the test holiday moves to the next free day
        assert date(2027, 3, 28) not in days
    finally:
        monkeypatch.undo()
        zh.public_holidays.cache_clear()


def test_no_sunday_is_ever_a_holiday() -> None:
    for year in range(2026, 2061):
        assert all(day.weekday() != 6 for day in public_holidays(year))


def test_christmas_day_promises_no_delivery_today() -> None:
    # Friday 25 Dec 2026, 09:00 would normally be "today"; it is a holiday.
    promise = ap.delivery_promise(lusaka(2026, 12, 25, 9, 0), "home")
    assert promise.delivery_date == date(2026, 12, 26)  # Saturday, homes only
    assert promise.day == "tomorrow"
    assert (promise.window_start, promise.window_end) == (time(11, 0), time(14, 0))


def test_christmas_eve_after_cutoff_skips_the_holiday() -> None:
    work = ap.delivery_promise(lusaka(2026, 12, 24, 15, 0), "work")
    assert work.delivery_date == date(2026, 12, 28)  # Mon: not 25th (holiday), 26th/27th weekend
    assert work.day == "later"


def test_christmas_eve_before_cutoff_still_delivers_today() -> None:
    promise = ap.delivery_promise(lusaka(2026, 12, 24, 9, 0), "home")
    assert promise.day == "today"


def test_day_before_a_holiday_after_cutoff_never_lands_on_it() -> None:
    # Thu 24 Dec after 14:00, home: Fri 25th is a holiday so Saturday.
    promise = ap.delivery_promise(lusaka(2026, 12, 24, 15, 0), "home")
    assert promise.delivery_date == date(2026, 12, 26)
    assert not is_public_holiday(promise.delivery_date)


def test_vendor_open_days_come_from_published_hours() -> None:
    from app.routers.products import _vendor_open_days

    hours = {"mon": "09:00-17:00", "sat": {"open": "09:00", "close": "13:00", "closed": False}}
    assert _vendor_open_days({"hours": hours}) == ["mon", "sat"]
    assert _vendor_open_days({"hours": {}}) is None  # unknown, not closed
    assert _vendor_open_days({"hours": None}) is None
    assert _vendor_open_days(None) is None
