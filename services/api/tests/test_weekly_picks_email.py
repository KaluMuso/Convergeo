"""Weekly picks email (#1388): off by default, proven opt-in only, honest items, one-click stop."""

from __future__ import annotations

import copy
import json
import re
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from app.main import create_app
from app.services.home_feed.personalization import UserSignals
from app.services.notifications.adapters.base import NoopAdapter
from app.services.notifications.adapters.email import ResendEmailAdapter
from app.services.notifications.alert_unsubscribe import (
    MARKETING_PURPOSE,
    make_unsubscribe_token,
    read_unsubscribe_token,
)
from app.services.notifications.dispatcher import NotificationDispatcher
from app.services.notifications.weekly_picks_email import with_live_picks
from app.services.notifications.weekly_picks_tick import WeeklyPicksTickResult, run_weekly_picks
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError
from tests.test_home_feed import _candidate

SECRET = "unit-test-unsubscribe-secret-0123456789"
WED = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)  # 10:00 in Lusaka
U1, U2 = (f"{n * 8}-1111-4111-8111-111111111111" for n in "12")
OPTED_IN = {
    "email": True,
    "marketing_email": True,
    "marketing_email_opt_in_at": "2026-11-23T10:00:00+00:00",
    "marketing_email_opt_in_source": "account_preferences",
}
N_ITEMS = 5


class Query:
    """The PostgREST calls this feature makes, over plain dict rows."""

    def __init__(self, db: Db, name: str) -> None:
        self.db, self.name = db, name
        self.tests: list[Any] = []
        self.op, self.single = "select", False
        self.body: dict[str, Any] = {}
        self.key: str | None = None
        self.count: int | None = None

    def select(self, *_a: Any) -> Query:
        return self

    def insert(self, body: dict[str, Any]) -> Query:
        self.op, self.body = "insert", body
        return self

    def update(self, body: dict[str, Any]) -> Query:
        self.op, self.body = "update", body
        return self

    def _where(self, test: Any) -> Query:
        self.tests.append(test)
        return self

    def eq(self, c: str, v: Any) -> Query:
        return self._where(lambda r: r.get(c) == v)

    def in_(self, c: str, v: list[Any]) -> Query:
        return self._where(lambda r: r.get(c) in v)

    def is_(self, c: str, _null: str) -> Query:
        return self._where(lambda r: r.get(c) is None)

    def gt(self, c: str, v: Any) -> Query:
        return self._where(lambda r: r.get(c) > v)

    def contains(self, c: str, v: dict[str, Any]) -> Query:
        return self._where(lambda r: v.items() <= (r.get(c) or {}).items())

    def or_(self, text: str) -> Query:
        now = text.split("lte.")[-1]
        return self._where(lambda r: not r.get("next_retry_at") or r["next_retry_at"] <= now)

    def order(self, c: str) -> Query:
        self.key = c
        return self

    def limit(self, n: int) -> Query:
        self.count = n
        return self

    def maybe_single(self) -> Query:
        self.single = True
        return self

    def execute(self) -> SimpleNamespace:
        self.db.calls.append(self.name)
        if self.name == self.db.broken:
            raise RuntimeError("database down")
        rows = self.db.rows(self.name)
        if self.op == "insert":
            if any(r.get("dedupe_key") == self.body["dedupe_key"] for r in rows):
                raise APIError({"code": "23505", "message": "duplicate"})
            stamp = self.db.now.isoformat()
            rows.append(
                {
                    "id": str(uuid.uuid4()),
                    "attempts": 0,
                    "created_at": stamp,
                    "updated_at": "v0",
                    **copy.deepcopy(self.body),
                }
            )
            return SimpleNamespace(data=[copy.deepcopy(rows[-1])])
        hit = [r for r in rows if all(t(r) for t in self.tests)]
        if self.op == "update":
            for row in hit:
                # Like the trigger: a new, later timestamp on every update.
                self.db.updates += 1
                changed = self.db.now + timedelta(microseconds=self.db.updates)
                row.update(copy.deepcopy(self.body), updated_at=changed.isoformat())
        if self.key is not None:
            key = self.key
            hit.sort(key=lambda r: r[key])
        data = copy.deepcopy(hit[: self.count])
        return SimpleNamespace(data=(data[0] if data else None) if self.single else data)


class Db:
    def __init__(self) -> None:
        self.now = WED
        self.calls: list[str] = []
        self.broken: str | None = None
        self.updates = 0
        self.sent: list[dict[str, Any]] = []
        self.scopes: list[str] = []
        self.emails: dict[str, str | None] = {U1: "buyer@example.com", U2: "two@example.com"}
        self.auth = SimpleNamespace(
            admin=SimpleNamespace(
                get_user_by_id=lambda uid: SimpleNamespace(
                    user=SimpleNamespace(email=self.emails.get(uid))
                )
            )
        )
        ids = range(1, N_ITEMS + 1)
        self.tables: dict[str, list[dict[str, Any]]] = {
            "profiles": [
                {
                    "id": U1,
                    "locale": "en",
                    "phone": None,
                    "notif_prefs": dict(OPTED_IN),
                    "whatsapp_opt_in_at": None,
                    "deleted_at": None,
                    "updated_at": "v0",
                }
            ],
            "vendors": [{"id": "v1", "status": "active"}],
            "products": [
                {"id": f"p{i}", "name": f"Item <b>{i}</b>", "slug": f"item-{i}", "status": "active"}
                for i in ids
            ],
            "listing_images": [
                {"listing_id": f"l{i}", "cloudinary_public_id": f"shop/{i}", "position": 1}
                for i in ids
            ],
            "vendor_listings": [
                {
                    "id": f"l{i}",
                    "vendor_id": "v1",
                    "product_id": f"p{i}",
                    "price_ngwee": 40_000 + i,
                    "compare_at_ngwee": None,
                    "status": "active",
                    "wholesale": False,
                    "sale_unit": "each",
                    "stock_mode": "tracked",
                    "stock_qty": 5,
                    "min_steps": 1,
                    "moq": 1,
                }
                for i in ids
            ],
        }

    @property
    def client(self) -> Db:
        return self

    def rows(self, name: str) -> list[dict[str, Any]]:
        return self.tables.setdefault(name, [])

    def table(self, name: str) -> Query:
        return Query(self, name)

    def rpc(self, _name: str, params: dict[str, Any]) -> Any:
        self.scopes.append(str(params.get("p_scope")))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=1))

    @property
    def prefs(self) -> dict[str, Any]:
        prefs: dict[str, Any] = self.rows("profiles")[0]["notif_prefs"]
        return prefs

    @property
    def outbox(self) -> list[dict[str, Any]]:
        return self.rows("notification_outbox")

    def item(self, n: int, name: str = "vendor_listings") -> dict[str, Any]:
        return self.rows(name)[n - 1]

    def tick(self, now: datetime = WED, after: str | None = None) -> WeeklyPicksTickResult:
        self.now = now
        return run_weekly_picks(self, now=now, after=after)

    async def dispatch(self, now: datetime = WED) -> Any:
        self.now = now

        def handler(request: httpx.Request) -> httpx.Response:
            self.sent.append(json.loads(request.content))
            return httpx.Response(200, json={"id": "e1"})

        self.whatsapp = NoopAdapter()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await NotificationDispatcher(
                self,
                {
                    "whatsapp": self.whatsapp,
                    "email": ResendEmailAdapter(api_key="re_test", client=http),
                },
                channel_pace_seconds={"email": 0},
            ).run_batch(now=now)


@pytest.fixture
def signals() -> dict[str, UserSignals]:
    return {uid: UserSignals(viewed_product_ids={"p1"}) for uid in (U1, U2)}


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch, signals: dict[str, UserSignals]) -> Db:
    for name in ("WEEKLY_PICKS_EMAILS", "ALERT_UNSUBSCRIBE_SECRET", "PUBLIC_API_HOST", "ENV"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PUBLIC_SITE_URL", raising=False)
    tick = "app.services.notifications.weekly_picks_tick"
    pool = [
        _candidate(f"l{i}", path="home/kitchen", price=1, product_id=f"p{i}", rating=5 - i / 10)
        for i in range(1, N_ITEMS + 1)
    ]
    monkeypatch.setattr(f"{tick}.build_catalog_candidates", lambda _c: pool)
    monkeypatch.setattr(f"{tick}.load_user_signals", lambda _c, uid, now: signals[uid])
    monkeypatch.setattr(
        "app.services.orders.email_recommendations.cloudinary_image_url",
        lambda pid: f"https://res.example/{pid}" if pid else None,
    )
    return Db()


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch, db: Db) -> None:
    monkeypatch.setenv("WEEKLY_PICKS_EMAILS", "true")
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET)


# --- Switch --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("flag", "secret"),
    [(None, SECRET), ("", SECRET), ("1", SECRET), ("true", None), ("true", "short")],
)
def test_off_or_without_a_secret_touches_nothing(
    db: Db, monkeypatch: pytest.MonkeyPatch, flag: str | None, secret: str | None
) -> None:
    if flag is not None:
        monkeypatch.setenv("WEEKLY_PICKS_EMAILS", flag)
    if secret is not None:
        monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", secret)
    assert db.tick() == WeeklyPicksTickResult(enabled=False)
    assert db.calls == []


@pytest.mark.parametrize("prefs", [OPTED_IN, {"email": False, "whatsapp": True}])
@pytest.mark.asyncio
async def test_switched_off_after_queueing_sends_nothing(
    db: Db, on: None, monkeypatch: pytest.MonkeyPatch, prefs: dict[str, Any]
) -> None:
    db.tick()
    db.rows("profiles")[0].update(notif_prefs=prefs, whatsapp_opt_in_at="2026-11-01T00:00:00Z")
    monkeypatch.setenv("WEEKLY_PICKS_EMAILS", "false")
    await db.dispatch()
    assert db.sent == [] and db.whatsapp.sent == []
    assert db.outbox[0]["payload"]["_suppressed"] is True


# --- The email -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_email_has_live_facts_real_discount_and_unsubscribe(db: Db, on: None) -> None:
    db.item(2)["compare_at_ngwee"] = 80_000
    db.item(3)["compare_at_ngwee"] = 40_100  # under the 5% floor: no discount shown
    assert db.tick().enqueued == 1
    (row,) = db.outbox
    assert row["dedupe_key"] == f"weekly_picks:{U1}:2026-W49:email"
    assert row["payload"] == {
        "recipient_id": U1,
        "week": "2026-W49",
        "listing_ids": ["l1", "l2", "l3", "l4", "l5"],
    }
    db.item(1)["price_ngwee"] = 123_456  # changed after queueing: the email shows this one
    assert (await db.dispatch()).sent == 1
    (mail,) = db.sent
    assert mail["to"] == ["buyer@example.com"]
    assert mail["from"] == "Convergeo Offers <offers@vergeo5.com>"
    assert mail["subject"] == "[Convergeo Offers] Picked for you: Item <b>1</b> and more"
    body, text = mail["html"], mail["text"]
    assert "Item &lt;b&gt;1&lt;/b&gt;" in body and "<b>1</b>" not in body
    assert "K1234.56" in body and "K1234.56" in text and "K400.01" not in body
    assert "K800.00</s>" in body and "-49%" in body and "(was K800.00, -49%)" in text
    assert body.count("<s ") == 1 and "K401.00" not in body + text
    link = r"/en/p/item-1\?listing=[^&]+&utm_source=email&utm_medium=marketing"
    assert re.search(link, text)
    token = make_unsubscribe_token(U1, purpose=MARKETING_PURPOSE)
    page = f"https://vergeo5.com/en/marketing-email/unsubscribe?token={token}"
    assert page in body and page in text
    assert mail["headers"] == {
        "List-Unsubscribe": (
            f"<https://api.vergeo5.com/marketing-email/unsubscribe?token={token}>"
        ),
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    stored = json.dumps(db.outbox)
    assert token not in stored and "buyer@example.com" not in stored


# --- Consent ---------------------------------------------------------------------------------

NO_CONSENT: list[dict[str, Any]] = [
    {},
    {"email": True},
    {**OPTED_IN, "email": False},
    {**OPTED_IN, "marketing_email": False},
    {**OPTED_IN, "marketing_email": "true"},
    {**OPTED_IN, "marketing_email_opt_in_at": None},
    {**OPTED_IN, "marketing_email_opt_in_at": " "},
    {"email": True, "marketing_email": True},
]


@pytest.mark.parametrize("prefs", NO_CONSENT)
def test_without_a_proven_opt_in_nothing_is_queued(db: Db, on: None, prefs: dict[str, Any]) -> None:
    db.rows("profiles")[0]["notif_prefs"] = prefs
    assert db.tick().enqueued == 0
    assert db.outbox == []


@pytest.mark.parametrize("prefs", NO_CONSENT)
@pytest.mark.asyncio
async def test_consent_withdrawn_after_queueing_wins(
    db: Db, on: None, prefs: dict[str, Any]
) -> None:
    db.tick()
    db.rows("profiles")[0].update(notif_prefs=prefs, whatsapp_opt_in_at="2026-11-01T00:00:00Z")
    assert (await db.dispatch()).skipped == 1
    assert db.sent == [] and db.whatsapp.sent == []
    assert db.outbox[0]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
async def test_consent_withdrawn_while_preparing_the_email_wins(
    db: Db, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.notifications.weekly_picks_email import with_live_picks

    db.tick()

    def withdraw_then_build(*args: Any, **kwargs: Any) -> Any:
        db.prefs["marketing_email"] = False
        return with_live_picks(*args, **kwargs)

    monkeypatch.setattr(
        "app.services.notifications.dispatcher.with_live_picks", withdraw_then_build
    )
    await db.dispatch()
    assert db.sent == []
    assert db.outbox[0]["payload"]["suppression_reason"] == "consent_revoked_before_send"


@pytest.mark.asyncio
async def test_deleted_account_gets_nothing(db: Db, on: None) -> None:
    db.tick()
    db.rows("profiles")[0]["deleted_at"] = "2026-12-02T00:00:00Z"
    await db.dispatch()
    assert db.sent == []
    db.outbox.clear()
    assert db.tick().checked == 0


@pytest.mark.asyncio
async def test_address_lookup_outage_retries_instead_of_failing(db: Db, on: None) -> None:
    db.tick()
    working = db.auth.admin.get_user_by_id

    def down(_uid: str) -> Any:
        raise RuntimeError("auth unavailable")

    db.auth.admin.get_user_by_id = down
    stats = await db.dispatch()
    assert (stats.retried, stats.failed, db.sent) == (1, 0, [])
    db.auth.admin.get_user_by_id = working
    await db.dispatch(WED + timedelta(hours=1))
    assert len(db.sent) == 1


@pytest.mark.asyncio
async def test_profile_outage_at_the_final_consent_check_retries(
    db: Db, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    db.tick()

    def break_then_build(*args: Any, **kwargs: Any) -> Any:
        built = with_live_picks(*args, **kwargs)
        db.broken = "profiles"
        return built

    monkeypatch.setattr("app.services.notifications.dispatcher.with_live_picks", break_then_build)
    stats = await db.dispatch()
    assert (stats.retried, stats.skipped, db.sent) == (1, 0, [])
    db.broken = None
    monkeypatch.setattr("app.services.notifications.dispatcher.with_live_picks", with_live_picks)
    await db.dispatch(WED + timedelta(hours=1))
    assert len(db.sent) == 1


# --- Timing ----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_one_email_per_week_and_no_repeats(db: Db, on: None) -> None:
    for _ in range(2):
        db.tick()
        await db.dispatch()
    db.tick(WED + timedelta(days=3))
    assert len(db.sent) == len(db.outbox) == 1
    # Next week all five items were already shown, so there is nothing new to send.
    assert db.tick(WED + timedelta(days=7)).enqueued == 0
    # Five weeks later they may come back.
    assert db.tick(WED + timedelta(weeks=5)).enqueued == 1


def _other_shop(monkeypatch: pytest.MonkeyPatch, db: Db, products: range) -> None:
    """A second shop's listing for each product, offered alongside the first shop's."""
    pool = [
        _candidate(f"l{i}", path="home/kitchen", price=1, product_id=f"p{i}", rating=5 - i / 10)
        for i in range(1, N_ITEMS + 1)
    ]
    for i in products:
        db.rows("vendor_listings").append({**db.item(i), "id": f"alt{i}"})
        db.rows("listing_images").append(
            {"listing_id": f"alt{i}", "cloudinary_public_id": f"shop/alt{i}", "position": 1}
        )
        pool.append(
            _candidate(f"alt{i}", path="home/kitchen", price=1, product_id=f"p{i}", rating=5)
        )
    monkeypatch.setattr(
        "app.services.notifications.weekly_picks_tick.build_catalog_candidates", lambda _c: pool
    )


@pytest.mark.asyncio
async def test_a_shown_product_does_not_return_through_another_shop(
    db: Db, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    db.tick()
    await db.dispatch()
    _other_shop(monkeypatch, db, range(1, 4))
    assert db.tick(WED + timedelta(days=7)).enqueued == 0
    assert db.tick(WED + timedelta(weeks=5)).enqueued == 1


def test_two_iso_weeks_are_never_back_to_back(db: Db, on: None) -> None:
    sunday = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    db.tick(sunday)
    db.outbox[0]["payload"]["listing_ids"] = []  # only the gap can stop the next one
    assert db.tick(sunday + timedelta(days=1)).enqueued == 0
    assert db.tick(sunday + timedelta(days=7)).enqueued == 1


@pytest.mark.asyncio
async def test_gap_is_counted_from_when_the_email_went_out(db: Db, on: None) -> None:
    wednesday = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)
    sunday = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    db.tick(wednesday)
    assert (await db.dispatch(sunday)).sent == 1
    db.outbox[0]["payload"]["listing_ids"] = []  # only the gap can stop the next one
    # Six days after queueing, but only two after the email arrived.
    assert db.tick(sunday + timedelta(days=2)).enqueued == 0
    assert db.tick(sunday + timedelta(days=7)).enqueued == 1


@pytest.mark.asyncio
async def test_sunday_night_leaves_the_week_to_monday(db: Db, on: None) -> None:
    # 21:00 Sunday in Lusaka: quiet hours would hold the email into next week, where it is dropped.
    sunday = datetime(2026, 12, 6, 19, 0, tzinfo=UTC)
    assert db.tick(sunday - timedelta(minutes=1)).enqueued == 1
    db.outbox.clear()
    assert db.tick(sunday).enqueued == 0
    assert db.outbox == []
    monday = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
    assert db.tick(monday).enqueued == 1
    assert (await db.dispatch(monday)).sent == 1


@pytest.mark.asyncio
async def test_an_unclear_send_counts_the_gap_from_the_attempt(db: Db, on: None) -> None:
    wednesday = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)
    sunday = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    db.tick(wednesday)
    db.outbox[0].update(status="failed", updated_at=sunday.isoformat())
    db.outbox[0]["payload"].update(delivery_unknown=True, listing_ids=[])
    assert db.tick(sunday + timedelta(days=2)).enqueued == 0
    assert db.tick(sunday + timedelta(days=7)).enqueued == 1


@pytest.mark.asyncio
async def test_quiet_hours_hold_the_email_until_morning(db: Db, on: None) -> None:
    db.tick()
    assert (await db.dispatch(WED.replace(hour=20))).skipped == 1  # 22:00 in Lusaka
    assert db.sent == [] and db.outbox[0]["next_retry_at"].startswith("2026-12-03T05:00")
    assert (await db.dispatch(datetime(2026, 12, 3, 5, 1, tzinfo=UTC))).sent == 1


@pytest.mark.asyncio
async def test_email_held_into_the_next_week_is_dropped(db: Db, on: None) -> None:
    db.tick()
    await db.dispatch(WED + timedelta(days=6))
    assert db.sent == []
    assert db.outbox[0]["payload"]["suppression_reason"] == "picks_no_longer_valid"


# --- Items -----------------------------------------------------------------------------------

HIDDEN: list[tuple[str, dict[str, Any]]] = [
    ("vendor_listings", {"stock_qty": 0}),
    ("vendor_listings", {"status": "paused"}),
    ("vendor_listings", {"wholesale": True}),
    ("vendor_listings", {"moq": 3}),
    ("vendor_listings", {"sale_unit": "metre"}),
    ("vendor_listings", {"price_ngwee": 0}),
    ("products", {"status": "draft"}),
    ("listing_images", {"cloudinary_public_id": "demo/kettle"}),
    ("listing_images", {"cloudinary_public_id": "staging-synthetic/x"}),
    ("listing_images", {"cloudinary_public_id": ""}),
]


@pytest.mark.parametrize(("table", "change"), HIDDEN)
@pytest.mark.asyncio
async def test_unfit_item_is_left_out_before_and_after_queueing(
    db: Db, on: None, table: str, change: dict[str, Any]
) -> None:
    db.item(1, table).update(change)
    db.tick()
    assert db.outbox[0]["payload"]["listing_ids"] == ["l2", "l3", "l4", "l5"]
    db.item(2, table).update(change)
    await db.dispatch()
    text = db.sent[0]["text"]
    assert "item-1" not in text and "item-2" not in text and "item-3" in text


@pytest.mark.asyncio
async def test_suspended_vendor_is_never_shown(db: Db, on: None) -> None:
    db.tick()
    db.rows("vendors")[0]["status"] = "suspended"
    await db.dispatch()
    assert db.sent == []
    db.outbox.clear()
    assert db.tick().enqueued == 0


@pytest.mark.asyncio
async def test_too_few_items_left_means_no_email(db: Db, on: None) -> None:
    db.tick()
    for n in (1, 2, 3):
        db.item(n)["stock_qty"] = 0
    await db.dispatch()
    assert db.sent == []
    assert db.outbox[0]["payload"]["suppression_reason"] == "picks_no_longer_valid"


def test_no_recent_activity_means_no_email(
    db: Db, on: None, signals: dict[str, UserSignals]
) -> None:
    signals[U1] = UserSignals()
    assert db.tick().enqueued == 0


def test_bought_product_is_not_suggested(db: Db, on: None, signals: dict[str, UserSignals]) -> None:
    signals[U1] = UserSignals(purchased_listing_ids={"l1"})
    db.tick()
    assert db.outbox[0]["payload"]["listing_ids"] == ["l2", "l3", "l4", "l5"]


def test_product_of_a_paused_bought_listing_is_not_suggested(
    db: Db, on: None, signals: dict[str, UserSignals]
) -> None:
    # Bought from a shop whose listing is now paused, so discovery no longer offers it.
    db.rows("vendor_listings").append(
        {**db.item(1), "id": "old", "vendor_id": "v2", "status": "paused"}
    )
    signals[U1] = UserSignals(viewed_product_ids={"p2"}, purchased_listing_ids={"old"})
    db.tick()
    assert db.outbox[0]["payload"]["listing_ids"] == ["l2", "l3", "l4", "l5"]


# --- Failures and paging ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_read_failure_retries_instead_of_sending(db: Db, on: None) -> None:
    db.tick()
    db.broken = "vendor_listings"
    assert (await db.dispatch()).retried == 1
    assert db.sent == [] and db.outbox[0]["status"] == "pending"


def test_one_failing_customer_does_not_stop_the_others(
    db: Db, on: None, signals: dict[str, UserSignals]
) -> None:
    db.rows("profiles").append({**copy.deepcopy(db.rows("profiles")[0]), "id": U2})
    del signals[U1]
    result = db.tick()
    assert (result.checked, result.enqueued, result.failed) == (2, 1, 1)
    assert db.outbox[0]["payload"]["recipient_id"] == U2


def test_one_customers_odd_time_zone_does_not_cost_the_others(db: Db, on: None) -> None:
    db.rows("profiles").append({**copy.deepcopy(db.rows("profiles")[0]), "id": U2})
    db.rows("profiles")[0]["notif_prefs"]["timezone"] = "Nowhere/Zone"
    assert db.tick().checked == 2
    assert U2 in {row["payload"]["recipient_id"] for row in db.outbox}


def test_customer_without_an_email_address_is_skipped(db: Db, on: None) -> None:
    db.emails[U1] = None
    assert db.tick().enqueued == 0 and db.outbox == []


def test_pages_through_customers(db: Db, on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.notifications.weekly_picks_tick.PAGE_SIZE", 1)
    db.rows("profiles").append({**copy.deepcopy(db.rows("profiles")[0]), "id": U2})
    first = db.tick()
    assert (first.enqueued, first.next_cursor) == (1, U1)
    second = db.tick(after=first.next_cursor)
    assert (second.enqueued, second.next_cursor) == (1, U2)
    assert db.tick(after=second.next_cursor).next_cursor is None


# --- HTTP ------------------------------------------------------------------------------------


@pytest.fixture
def http(db: Db, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    wrapper = MagicMock()
    wrapper.client = db
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.ratelimit.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET)
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield client


def test_tick_requires_the_internal_token(http: TestClient, db: Db) -> None:
    url = "/internal/retention/weekly-picks-tick"
    assert http.post(url).status_code == 401
    assert http.post(url, headers={"X-Internal-Token": "wrong"}).status_code == 401
    headers = {"X-Internal-Token": "dev-internal-retention"}
    off = http.post(url, headers=headers)
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert http.post(f"{url}?after=x", headers=headers).status_code == 422
    assert db.outbox == []


def _url(token: str) -> str:
    return f"/marketing-email/unsubscribe?token={token}"


def test_get_changes_nothing_and_post_withdraws_only_marketing_email(
    http: TestClient, db: Db
) -> None:
    db.prefs.update(sms=False, review_request=True, onboarding={"interests": ["events"]})
    before = copy.deepcopy(db.rows("profiles"))
    url = _url(make_unsubscribe_token(U1, purpose=MARKETING_PURPOSE))
    seen = http.get(url, follow_redirects=False)
    assert seen.status_code == 303
    assert seen.headers["location"].startswith(
        "https://vergeo5.com/en/marketing-email/unsubscribe?token="
    )
    assert http.head(url).status_code == 405
    assert db.rows("profiles") == before
    for _ in range(2):
        done = http.post(url, data={"List-Unsubscribe": "One-Click"})
        assert done.status_code == 200 and done.json() == {"status": "off"}
        assert db.prefs == {
            "email": True,
            "marketing_email": False,
            "sms": False,
            "review_request": True,
            "onboarding": {"interests": ["events"]},
        }
    assert "write_standard" in db.scopes


def test_wrong_tokens_change_nothing(http: TestClient, db: Db) -> None:
    alert_token = make_unsubscribe_token(U1)  # same id and key, other purpose
    good = make_unsubscribe_token(U1, purpose=MARKETING_PURPOSE)
    assert read_unsubscribe_token(good) is None
    for token in ("", U1, "x" * 64, alert_token, good[:-1], f"{good}="):
        for method in ("GET", "POST"):
            assert http.request(method, _url(token), follow_redirects=False).status_code == 404
    assert db.prefs == OPTED_IN


def test_unknown_customer_is_harmless_and_failure_is_reported(http: TestClient, db: Db) -> None:
    assert http.post(_url(make_unsubscribe_token(U2, purpose=MARKETING_PURPOSE))).status_code == 200
    db.broken = "profiles"
    response = http.post(_url(make_unsubscribe_token(U1, purpose=MARKETING_PURPOSE)))
    assert response.status_code == 500
    assert db.prefs == OPTED_IN
