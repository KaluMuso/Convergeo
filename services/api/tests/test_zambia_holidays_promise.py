"""Public holidays: no delivery is promised on a day nobody works (Postgres-free)."""

from __future__ import annotations

from datetime import date, datetime, time
from types import SimpleNamespace

import pytest
from app.routers.checkout import PickupLocationOut, _delivering_open_days, _open_days_of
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


MON_TO_FRI = ["mon", "tue", "wed", "thu", "fri"]


def test_a_shop_closed_on_wednesday_is_not_promised_delivery_that_day() -> None:
    wed = lusaka(2026, 11, 11, 9, 0)
    assert ap.delivery_promise(wed, "home").day == "today"
    promise = ap.delivery_promise(wed, "home", open_days=["mon", "tue", "thu", "fri", "sat"])
    assert promise.delivery_date == date(2026, 11, 12)
    assert promise.day == "tomorrow"
    assert (promise.window_start, promise.window_end) == (time(12, 0), time(14, 30))


def test_a_closed_saturday_and_sunday_roll_the_promise_to_monday() -> None:
    fri_afternoon = lusaka(2026, 11, 13, 15, 0)
    assert ap.delivery_promise(fri_afternoon, "home").delivery_date == date(2026, 11, 14)
    promise = ap.delivery_promise(fri_afternoon, "home", open_days=MON_TO_FRI)
    assert promise.delivery_date == date(2026, 11, 16)
    assert promise.day == "later"


def test_a_closed_next_day_is_skipped() -> None:
    wed_afternoon = lusaka(2026, 11, 11, 15, 0)
    promise = ap.delivery_promise(wed_afternoon, "home", open_days=["mon", "tue", "wed", "fri"])
    assert promise.delivery_date == date(2026, 11, 13)


def test_sunday_only_hours_promise_no_day_at_all() -> None:
    # Nobody delivers on a Sunday, so the shop confirms the day (never an ordinary day).
    wed = lusaka(2026, 11, 11, 9, 0)
    with pytest.raises(ap.NoDeliveryDay):
        ap.delivery_promise(wed, "home", open_days=["sun"])
    assert ap.shop_delivery_promise(wed, "home", open_days=["sun"]) is None
    assert ap.shop_delivery_promise(wed, "home", open_days=[]) is None


def test_common_open_days_is_what_every_shop_shares() -> None:
    assert ap.common_open_days([MON_TO_FRI, ["wed", "thu", "fri", "sat"]]) == ["wed", "thu", "fri"]
    assert ap.common_open_days([None, ["mon", "tue"]]) == ["mon", "tue"]  # unknown hours: no limit
    assert ap.common_open_days([]) is None
    assert ap.common_open_days([None]) is None
    # Nothing shared is not "unknown": an empty list means no day can be promised.
    assert ap.common_open_days([["mon"], ["tue"]]) == []


def test_shops_that_share_no_open_day_promise_no_day() -> None:
    # One shop Mon and Tue, one shop Fri, ordered Wed 30 Dec 2026 15:00: no ordinary day.
    open_days = ap.common_open_days([["mon", "tue"], ["fri"]])
    assert (
        ap.shop_delivery_promise(lusaka(2026, 12, 30, 15, 0), "home", open_days=open_days) is None
    )


def _location(hours: dict[str, str]) -> PickupLocationOut:
    return PickupLocationOut(landmark="Cairo Road", lat=-15.4, lng=28.3, hours=hours)


def test_open_days_come_from_the_shops_published_hours() -> None:
    weekdays = {day: "09:00-17:00" for day in MON_TO_FRI}
    assert _open_days_of(_location(weekdays)) == MON_TO_FRI
    assert _open_days_of(_location({})) is None  # unknown hours: no limit
    assert _open_days_of(None) is None


class _FakeClient:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows

    def table(self, _name: str) -> _FakeClient:
        return self

    def select(self, *_args: object) -> _FakeClient:
        return self

    def in_(self, *_args: object) -> _FakeClient:
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=self.rows)


def test_delivering_shops_share_only_the_days_they_are_all_open() -> None:
    def row(vendor: str, days: list[str]) -> dict[str, object]:
        return {
            "vendor_id": vendor,
            "lat": -15.4,
            "lng": 28.3,
            "landmark": "Cairo Road",
            "hours": {day: "09:00-17:00" for day in days},
        }

    service = SimpleNamespace(
        client=_FakeClient([row("v1", MON_TO_FRI), row("v2", ["wed", "thu", "fri", "sat"])])
    )
    assert _delivering_open_days(service, ["v1", "v2"]) == ["wed", "thu", "fri"]


def test_a_shop_hours_lookup_failure_never_blocks_the_promise() -> None:
    class Broken:
        def table(self, _name: str) -> Broken:
            raise RuntimeError("db down")

    # Not "unknown hours": no day is promised and the shop confirms it.
    days = _delivering_open_days(SimpleNamespace(client=Broken()), ["v1"])
    assert days == []
    assert ap.shop_delivery_promise(lusaka(2026, 11, 11, 9, 0), "home", open_days=days) is None


def test_saturday_only_hours_and_a_work_address_promise_no_day() -> None:
    # Nobody delivers to a work address on Saturday: Mon 4 Jan 2027 09:00 must not say today.
    mon = lusaka(2027, 1, 4, 9, 0)
    assert ap.shop_delivery_promise(mon, "work", open_days=["sat"]) is None
    assert ap.shop_delivery_promise(mon, "work", open_days=["sat", "sun"]) is None
    with pytest.raises(ap.NoDeliveryDay):
        ap.delivery_promise(mon, "work", open_days=["sat"])
    # A home address still gets the Saturday.
    home = ap.shop_delivery_promise(mon, "home", open_days=["sat"])
    assert home is not None and home.delivery_date == date(2027, 1, 9)


def test_buyer_promise_is_never_today_and_skips_sunday_holiday_and_closed_days() -> None:
    """The checkout shows the next working day; the fee still uses delivery_promise bands."""
    morning_wed = lusaka(2026, 11, 11, 9, 0)
    promise = ap.shop_delivery_promise(morning_wed, "home")
    assert promise is not None and promise.day == "tomorrow"
    assert promise.delivery_date.isoformat() == "2026-11-12"
    assert (promise.window_start.hour, promise.window_end.minute) == (12, 30)
    # Saturday morning: never the same Saturday; Sunday is skipped, so Monday.
    sat = ap.shop_delivery_promise(lusaka(2026, 11, 21, 8, 0), "home")
    assert sat is not None and sat.delivery_date.isoformat() == "2026-11-23"
    # Christmas Eve morning: 25 Dec is a holiday, so Saturday 26 Dec.
    eve = ap.shop_delivery_promise(lusaka(2026, 12, 24, 8, 0), "home")
    assert eve is not None and eve.delivery_date.isoformat() == "2026-12-26"
    # A shop closed on Thursday: Friday.
    closed = ap.shop_delivery_promise(
        morning_wed, "home", open_days=["mon", "tue", "wed", "fri", "sat"]
    )
    assert closed is not None and closed.delivery_date.isoformat() == "2026-11-13"


def test_the_fee_promise_still_offers_same_day_bands() -> None:
    """delivery_promise (fees) is unchanged by the buyer-facing promise."""
    morning_wed = lusaka(2026, 11, 11, 9, 0)
    assert ap.delivery_promise(morning_wed, "home").day == "today"
