"""Price-drop / back-in-stock emails (#1389): off by default, honest, one-click unsubscribe."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import httpx
import pytest
from app.main import create_app
from app.routers.internal_retention import TickResult, run_listing_alerts
from app.routers.retention import _saved_alert
from app.services import db_chunk
from app.services.notifications.adapters.base import FailureKind, NoopAdapter
from app.services.notifications.adapters.email import ResendEmailAdapter
from app.services.notifications.alert_unsubscribe import (
    alert_emails_enabled,
    make_unsubscribe_token,
    read_unsubscribe_token,
)
from app.services.notifications.dispatcher import NotificationDispatcher, marketing_consent_ok
from app.supabase_client import SupabaseServiceClient
from fastapi.testclient import TestClient
from tests.test_dispatcher import InMemoryOutboxStore
from tests.test_home_feed import FakeClient, FakeQuery

SECRET = "unit-test-unsubscribe-secret-0123456789"
DAY = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
NIGHT = datetime(2026, 11, 30, 21, 0, tzinfo=UTC)  # 23:00 in Lusaka
DROP, STOCK = (f"{n * 8}-1111-4111-8111-111111111111" for n in "12")
SUBS = "listing_alert_subscriptions"


OFFERS_TICKED = {
    "marketing_email": True,
    "marketing_email_opt_in_at": "2026-12-23T10:00:00+00:00",
}


class World(InMemoryOutboxStore):
    """Outbox + profiles from the dispatcher fakes; catalogue and alerts from FakeClient."""

    def __init__(self) -> None:
        super().__init__()
        self.db = FakeClient()
        self.sent: list[dict[str, Any]] = []
        self.broken: str | None = None
        self.user_emails["u1"] = "buyer@example.com"
        # "Send me offers" ticked: price drops are only emailed to people who did.
        self.profiles["u1"] = {"id": "u1", "locale": "en", "notif_prefs": dict(OFFERS_TICKED)}
        self.db.table("vendors").rows.append({"id": "v1", "status": "active"})
        self.db.table("products").rows.append(
            {"id": "p1", "name": "Kettle <b>2L</b>", "slug": "kettle-2l", "status": "active"}
        )
        for lid, stock in (("l-drop", 5), ("l-stock", 3)):
            self.db.table("vendor_listings").rows.append(
                {
                    "id": lid,
                    "vendor_id": "v1",
                    "product_id": "p1",
                    "price_ngwee": 40_000,
                    "status": "active",
                    "stock_mode": "tracked",
                    "stock_qty": stock,
                }
            )
        for sid, lid, kind in (
            (DROP, "l-drop", "price_drop"),
            (STOCK, "l-stock", "back_in_stock"),
        ):
            self.db.table(SUBS).rows.append(
                {
                    "id": sid,
                    "user_id": "u1",
                    "listing_id": lid,
                    "kind": kind,
                    "baseline_price_ngwee": 50_000,
                    "target_price_ngwee": None,
                    "active": True,
                }
            )

    def table(self, name: str) -> Any:
        if name in {"notification_outbox", "profiles", "feature_flags"}:
            return super().table(name)
        if name == self.broken:
            raise RuntimeError("database down")
        return self.db.table(name)

    def only(self, sid: str) -> dict[str, Any]:
        self.db.table(SUBS).rows = [r for r in self.db.table(SUBS).rows if r["id"] == sid]
        return self.db.table(SUBS).rows[0]

    def listing(self, lid: str) -> dict[str, Any]:
        return next(r for r in self.db.table("vendor_listings").rows if r["id"] == lid)

    def tick(self) -> None:
        run_listing_alerts(self, now=DAY, result=TickResult())

    async def dispatch(self, now: datetime = DAY, status: int = 200) -> Any:
        def handler(request: httpx.Request) -> httpx.Response:
            self.sent.append(json.loads(request.content))
            return httpx.Response(status, json={"id": "e1"})

        service = SupabaseServiceClient(MagicMock())
        service._client = self  # type: ignore[assignment]
        self.whatsapp = NoopAdapter()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await NotificationDispatcher(
                service,
                {
                    "whatsapp": self.whatsapp,
                    "email": ResendEmailAdapter(api_key="re_test", client=http),
                },
                channel_pace_seconds={"email": 0},
            ).run_batch(now=now)

    def row(self) -> dict[str, Any]:
        (row,) = self.outbox.values()
        return row


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LISTING_ALERT_EMAILS", "true")
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET)


@pytest.fixture(autouse=True)
def off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LISTING_ALERT_EMAILS", "ALERT_UNSUBSCRIBE_SECRET", "PUBLIC_API_HOST", "ENV"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PUBLIC_SITE_URL", raising=False)


# --- Switch --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("flag", "secret"),
    [(None, SECRET), ("", SECRET), ("1", SECRET), ("true", None), ("true", ""), ("true", "short")],
)
@pytest.mark.asyncio
async def test_off_or_without_a_secret_nothing_changes_and_nothing_is_sent(
    world: World, monkeypatch: pytest.MonkeyPatch, flag: str | None, secret: str | None
) -> None:
    if flag is not None:
        monkeypatch.setenv("LISTING_ALERT_EMAILS", flag)
    if secret is not None:
        monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", secret)
    assert alert_emails_enabled() is False
    world.only(DROP)
    world.tick()
    # Exactly the row that is written today.
    row = world.row()
    assert row["channel"] == "whatsapp"
    assert row["dedupe_key"] == f"price_drop:{DROP}:40000:whatsapp"
    assert row["payload"] == {
        "recipient_id": "u1",
        "listing_id": "l-drop",
        "price_ngwee": 40_000,
        "previous_price_ngwee": 50_000,
    }
    world.profiles["u1"]["notif_prefs"] = {"email": True, **OFFERS_TICKED}
    stats = await world.dispatch()
    assert stats.failed == 1 and world.sent == []


def test_price_drop_needs_send_me_offers_and_back_in_stock_does_not(on: None) -> None:
    ticked = dict(OFFERS_TICKED)
    assert marketing_consent_ok("email", {}, ticked, "price_drop_alert") is True
    for prefs in (
        {},
        {"email": True},
        {"marketing_email": True},  # no recorded time: never written by the API
        {**ticked, "marketing_email": False},
        {**ticked, "email": False},
    ):
        assert marketing_consent_ok("email", {}, prefs, "price_drop_alert") is False
    assert marketing_consent_ok("email", {}, {}, "back_in_stock_alert") is True


@pytest.mark.parametrize("prefs", [{}, {"email": True}, {"marketing_email": False}])
@pytest.mark.asyncio
async def test_price_drop_without_the_tick_is_not_emailed(
    world: World, on: None, prefs: dict[str, Any]
) -> None:
    world.profiles["u1"]["notif_prefs"] = dict(prefs)
    world.only(DROP)
    world.tick()
    assert (await world.dispatch()).skipped == 1
    assert world.sent == []
    assert world.row()["payload"]["suppression_reason"] == "marketing_opt_out"
    assert world.profiles["u1"]["notif_prefs"] == prefs  # never ticked for them


@pytest.mark.asyncio
async def test_tick_removed_after_the_alert_was_queued_sends_nothing(
    world: World, on: None
) -> None:
    world.only(DROP)
    world.tick()
    world.profiles["u1"]["notif_prefs"] = {**OFFERS_TICKED, "marketing_email": False}
    assert (await world.dispatch()).skipped == 1
    assert world.sent == []


@pytest.mark.asyncio
async def test_back_in_stock_is_emailed_without_the_tick(world: World, on: None) -> None:
    world.profiles["u1"]["notif_prefs"] = {}
    world.only(STOCK)
    world.tick()
    assert (await world.dispatch()).sent == 1


@pytest.mark.parametrize(
    "prefs, ok",
    [
        (OFFERS_TICKED, True),
        ({}, False),
        ({**OFFERS_TICKED, "email": False}, False),
        (None, False),
    ],
)
def test_saved_price_alert_says_whether_it_can_be_emailed(
    world: World, on: None, prefs: dict[str, Any] | None, ok: bool
) -> None:
    world.profiles["u1"]["notif_prefs"] = prefs
    row = {**world.db.table(SUBS).rows[0]}
    assert _saved_alert(world, "u1", row).price_drop_email_ok is ok
    assert _saved_alert(world, "u1", {**row, "kind": "back_in_stock"}).price_drop_email_ok is None


def test_saved_price_alert_says_nothing_about_email_while_switched_off(world: World) -> None:
    row = {**world.db.table(SUBS).rows[0]}
    assert _saved_alert(world, "u1", row).price_drop_email_ok is None


def test_saved_price_alert_is_not_promised_when_the_setting_cannot_be_read(on: None) -> None:
    class Broken:
        def table(self, _name: str) -> Any:
            raise RuntimeError("database down")

    row = {"id": DROP, "listing_id": "l-drop", "kind": "price_drop"}
    assert _saved_alert(Broken(), "u1", row).price_drop_email_ok is None


def test_consent_rule_only_changes_while_switched_on(on: None) -> None:
    for template in ("back_in_stock_alert",):
        assert marketing_consent_ok("email", {}, {}, template) is True
        for value in (False, "false", 0, "yes"):
            assert marketing_consent_ok("email", {}, {"email": value}, template) is False
        assert marketing_consent_ok("sms", {}, {"sms": True}, template) is False
    assert marketing_consent_ok("email", {}, {}, "saved_search_alert") is False


def test_consent_rule_stays_strict_while_switched_off() -> None:
    assert marketing_consent_ok("email", {}, {}, "price_drop_alert") is False


# --- The emails ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_price_drop_email_has_real_facts_and_unsubscribe(world: World, on: None) -> None:
    world.only(DROP)
    world.tick()
    assert (await world.dispatch()).sent == 1
    (mail,) = world.sent
    assert mail["to"] == ["buyer@example.com"]
    assert mail["subject"] == (
        "[Convergeo Order] Price drop: Kettle <b>2L</b> is now K400.00"
    )  # a subject is plain text
    body = mail["html"]
    assert "Kettle &lt;b&gt;2L&lt;/b&gt;" in body and "<b>2L</b>" not in body
    assert "K400.00" in body and "<s>K500.00</s>" in body
    assert "https://vergeo5.com/en/p/kettle-2l" in body
    token = make_unsubscribe_token(DROP)
    page = f"https://vergeo5.com/en/alerts/unsubscribe?token={token}"
    assert page in body and page in mail["text"]
    assert mail["headers"] == {
        "List-Unsubscribe": f"<https://api.vergeo5.com/alerts/unsubscribe?token={token}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    assert token not in json.dumps(world.row())  # never stored
    world.tick()
    assert len(world.outbox) == 1  # no second email without a further drop


@pytest.mark.asyncio
async def test_back_in_stock_email(world: World, on: None) -> None:
    world.only(STOCK)
    world.tick()
    assert (await world.dispatch()).sent == 1
    (mail,) = world.sent
    assert "Back in stock: Kettle" in mail["subject"]
    assert "K400.00" in mail["html"] and "Before" not in mail["html"]
    assert "K500.00" not in mail["html"]  # never a "was" price on a restock
    assert make_unsubscribe_token(STOCK) in mail["html"]


@pytest.mark.asyncio
async def test_staging_links_never_point_at_production(
    world: World, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENV", "staging")
    world.only(DROP)
    world.tick()
    await world.dispatch()
    assert "https://vergeo5.com" not in world.sent[0]["html"]
    assert "https://api.staging.vergeo5.com/" in world.sent[0]["headers"]["List-Unsubscribe"]


@pytest.mark.parametrize("prefs", [{"email": False}, {"email": False, "whatsapp": True}])
@pytest.mark.asyncio
async def test_email_switched_off_means_no_alert(
    world: World, on: None, prefs: dict[str, Any]
) -> None:
    world.profiles["u1"].update(notif_prefs=prefs, whatsapp_opt_in_at="2026-12-01T00:00:00+00:00")
    world.only(DROP)
    world.tick()
    assert (await world.dispatch()).skipped == 1
    assert world.sent == [] and world.whatsapp.sent == []
    assert world.row()["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
async def test_quiet_hours_hold_the_email_until_morning(world: World, on: None) -> None:
    world.only(DROP)
    world.tick()
    assert (await world.dispatch(NIGHT)).skipped == 1
    assert world.sent == [] and world.row()["status"] == "pending"
    assert world.row()["next_retry_at"].startswith("2026-12-01T05:00")  # 07:00 in Lusaka


@pytest.mark.parametrize("price", [50_000, 60_000, 40_000])
def test_no_drop_no_alert(world: World, on: None, price: int) -> None:
    sub = world.only(DROP)
    sub["baseline_price_ngwee"] = 40_000
    world.listing("l-drop")["price_ngwee"] = price
    world.tick()
    assert world.outbox == {}


@pytest.mark.parametrize(
    "change",
    [
        {"price_ngwee": 50_000},
        {"price_ngwee": 55_000},
        {"stock_qty": 0},
        {"status": "paused"},
    ],
)
@pytest.mark.asyncio
async def test_alert_that_stopped_being_true_is_not_sent(
    world: World, on: None, change: dict[str, Any]
) -> None:
    world.only(DROP)
    world.tick()
    world.listing("l-drop").update(change)
    assert (await world.dispatch()).skipped == 1
    assert world.sent == []
    assert world.row()["payload"]["suppression_reason"] == "alert_no_longer_valid"


@pytest.mark.asyncio
async def test_price_above_the_wanted_price_is_not_sent(world: World, on: None) -> None:
    world.only(DROP)["target_price_ngwee"] = 42_000
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 45_000
    await world.dispatch()
    assert world.sent == []


@pytest.mark.asyncio
async def test_two_drops_in_one_night_send_one_email(world: World, on: None) -> None:
    sub = world.only(DROP)
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 30_000
    world.tick()
    assert len(world.outbox) == 1
    await world.dispatch()
    (mail,) = world.sent
    assert "K300.00" in mail["html"] and "<s>K500.00</s>" in mail["html"]
    assert sub["baseline_price_ngwee"] == 30_000


@pytest.mark.asyncio
async def test_sold_out_again_keeps_the_restock_alert_waiting(world: World, on: None) -> None:
    sub = world.only(STOCK)
    world.tick()
    assert sub["active"] is False
    world.listing("l-stock")["stock_qty"] = 0
    await world.dispatch()
    assert world.sent == [] and sub["active"] is True
    # Back again the same day: the second restock must still reach the customer.
    world.listing("l-stock")["stock_qty"] = 3
    world.tick()
    await world.dispatch()
    assert len(world.sent) == 1 and sub["active"] is False


@pytest.mark.asyncio
async def test_drop_missed_while_sold_out_is_sent_when_it_returns(world: World, on: None) -> None:
    sub = world.only(DROP)
    world.tick()
    world.listing("l-drop")["stock_qty"] = 0
    await world.dispatch()
    assert world.sent == [] and sub["baseline_price_ngwee"] == 50_000
    world.listing("l-drop")["stock_qty"] = 5
    world.tick()
    await world.dispatch()
    (mail,) = world.sent
    assert "K400.00" in mail["html"] and "<s>K500.00</s>" in mail["html"]


@pytest.mark.asyncio
async def test_drop_that_bounced_back_does_not_silence_the_next(world: World, on: None) -> None:
    sub = world.only(DROP)
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 50_000
    await world.dispatch()
    assert world.sent == [] and sub["baseline_price_ngwee"] == 50_000
    world.listing("l-drop")["price_ngwee"] = 40_000
    world.tick()
    await world.dispatch()
    assert len(world.sent) == 1


@pytest.mark.asyncio
async def test_bounce_above_the_wanted_price_keeps_the_next_drop(world: World, on: None) -> None:
    sub = world.only(DROP)
    sub["target_price_ngwee"] = 40_000
    world.listing("l-drop")["price_ngwee"] = 39_000
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 45_000
    await world.dispatch()
    assert world.sent == [] and sub["baseline_price_ngwee"] == 50_000
    world.listing("l-drop")["price_ngwee"] = 39_500
    world.tick()
    await world.dispatch()
    assert len(world.sent) == 1


def test_hidden_shop_queues_nothing_and_keeps_both_alerts(world: World, on: None) -> None:
    world.db.table("vendors").rows[0]["status"] = "suspended"
    world.tick()
    assert world.outbox == {}
    assert all(row["active"] for row in world.db.table(SUBS).rows)


@pytest.mark.parametrize("gone", ["vendor", "product", "unsubscribed", "other_user", "no_id"])
@pytest.mark.asyncio
async def test_never_sent_for_hidden_items_or_someone_elses_alert(
    world: World, on: None, gone: str
) -> None:
    sub = world.only(DROP)
    world.tick()
    if gone == "vendor":
        world.db.table("vendors").rows[0]["status"] = "suspended"
    elif gone == "product":
        world.db.table("products").rows[0]["status"] = "draft"
    elif gone == "unsubscribed":
        world.db.table(SUBS).rows.clear()
    elif gone == "other_user":
        sub["user_id"] = "u2"
    else:
        del world.row()["payload"]["alert_id"]
    assert (await world.dispatch()).skipped == 1
    assert world.sent == []


@pytest.mark.asyncio
async def test_read_failure_retries_instead_of_dropping(world: World, on: None) -> None:
    world.only(DROP)
    world.tick()
    world.broken = "vendor_listings"
    assert (await world.dispatch()).retried == 1
    assert world.row()["status"] == "pending" and world.sent == []


@pytest.mark.asyncio
async def test_switched_off_after_queueing_sends_nothing(
    world: World, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.profiles["u1"]["notif_prefs"] = {"email": True}
    world.only(DROP)
    world.tick()
    monkeypatch.setenv("LISTING_ALERT_EMAILS", "false")
    await world.dispatch()
    assert world.sent == []


@pytest.mark.asyncio
async def test_adapter_refuses_an_alert_without_live_facts(on: None) -> None:
    from app.services.notifications.adapters.base import OutboxMessage

    result = await ResendEmailAdapter(api_key="re_test").send(
        OutboxMessage(
            id="1",
            dedupe_key="price_drop:x:1:email",
            channel="email",
            template="price_drop_alert",
            payload={"email": "a@example.com", "price_ngwee": 1},
        )
    )
    assert result.success is False and result.failure_kind is FailureKind.PERMANENT


# --- Unsubscribe -----------------------------------------------------------------------------


@pytest.fixture
def http(world: World, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    wrapper = MagicMock()
    wrapper.client = world
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.core.ratelimit.get_supabase_service_client", lambda: wrapper)
    world.rpc = world.db.rpc  # type: ignore[attr-defined]
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET)
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield client


def _ids(world: World) -> set[str]:
    return {row["id"] for row in world.db.table(SUBS).rows}


def test_get_changes_nothing_and_post_turns_off_only_that_alert(
    http: TestClient, world: World
) -> None:
    url = f"/alerts/unsubscribe?token={make_unsubscribe_token(DROP)}"
    seen = http.get(url, follow_redirects=False)
    assert seen.status_code == 303
    assert seen.headers["location"].startswith("https://vergeo5.com/en/alerts/unsubscribe?token=")
    assert http.head(url).status_code == 405
    assert _ids(world) == {DROP, STOCK}
    # What a mail provider sends (RFC 8058), without sign-in, then repeated.
    for _ in range(2):
        done = http.post(url, data={"List-Unsubscribe": "One-Click"})
        assert done.status_code == 200 and done.json() == {"status": "off"}
        assert _ids(world) == {STOCK}
    # The only counter used is one that is already registered.
    assert {p["p_scope"] for n, p in world.db.rpc_calls if n == "bump_rate_counter"} == {
        "write_standard"
    }


def test_bad_or_forged_tokens_change_nothing(
    http: TestClient, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    good = make_unsubscribe_token(DROP)
    signature = base64.urlsafe_b64decode(good)[16:]
    # My signature on another person's alert id.
    swapped = base64.urlsafe_b64encode(UUID(STOCK).bytes + signature).decode()
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET[::-1])
    other_key = make_unsubscribe_token(DROP)
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET)
    flipped = good[:-1] + ("A" if good[-1] != "A" else "B")
    for token in ("", DROP, "x" * 64, swapped, other_key, flipped, good + "=", f"{good}\n", "é"):
        for method in ("GET", "POST"):
            response = http.request(
                method, "/alerts/unsubscribe", params={"token": token}, follow_redirects=False
            )
            assert response.status_code == 404, (method, token)
    assert http.post("/alerts/unsubscribe", params={"token": "a" * 5000}).status_code == 422
    assert _ids(world) == {DROP, STOCK}


@pytest.mark.parametrize("secret", ["", "short"])
def test_missing_secret_refuses_every_token(
    http: TestClient, world: World, monkeypatch: pytest.MonkeyPatch, secret: str
) -> None:
    token = make_unsubscribe_token(DROP)
    monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", secret)
    assert read_unsubscribe_token(token) is None
    with pytest.raises(RuntimeError):
        make_unsubscribe_token(DROP)
    assert http.post(f"/alerts/unsubscribe?token={token}").status_code == 404
    assert _ids(world) == {DROP, STOCK}


def test_failed_delete_is_reported_not_hidden(http: TestClient, world: World) -> None:
    world.broken = SUBS
    url = f"/alerts/unsubscribe?token={make_unsubscribe_token(DROP)}"
    assert http.post(url).status_code == 500


@pytest.mark.asyncio
async def test_a_second_drop_before_sending_is_announced_only_once(world: World, on: None) -> None:
    sub = world.only(DROP)
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 30_000
    await world.dispatch()
    world.tick()
    await world.dispatch()

    assert len(world.sent) == 1
    assert "K300" in world.sent[0]["subject"]
    assert sub["baseline_price_ngwee"] == 30_000


@pytest.mark.asyncio
async def test_after_a_partial_rebound_the_next_drop_is_still_announced(
    world: World, on: None
) -> None:
    sub = world.only(DROP)
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 45_000
    await world.dispatch()
    assert sub["baseline_price_ngwee"] == 45_000

    world.listing("l-drop")["price_ngwee"] = 42_000
    world.tick()
    await world.dispatch()
    assert len(world.sent) == 2
    assert "K420" in world.sent[1]["subject"]


@pytest.mark.asyncio
async def test_two_queued_drops_then_a_bounce_keep_the_original_price(
    world: World, on: None
) -> None:
    sub = world.only(DROP)
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 30_000
    world.tick()
    world.listing("l-drop")["price_ngwee"] = 50_000
    await world.dispatch()
    assert world.sent == [] and sub["baseline_price_ngwee"] == 50_000

    world.listing("l-drop")["price_ngwee"] = 42_000
    world.tick()
    await world.dispatch()
    assert len(world.sent) == 1 and "K420" in world.sent[0]["subject"]


@pytest.mark.asyncio
async def test_subscribing_again_while_queued_sends_one_restock_email(
    world: World, on: None
) -> None:
    sub = world.only(STOCK)
    world.tick()
    sub["active"] = True
    world.tick()
    assert sub["active"] is False and len(world.outbox) == 1
    await world.dispatch()
    assert len(world.sent) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("sid", "status"), [(DROP, 500), (STOCK, 429), (DROP, 422)])
async def test_an_email_that_never_left_only_reopens_the_alert_for_passing_errors(
    world: World, on: None, sid: str, status: int
) -> None:
    sub = world.only(sid)
    world.tick()
    for attempt in range(6):
        await world.dispatch(DAY + timedelta(hours=attempt), status=status)
    assert world.row()["status"] == "failed"

    world.tick()
    await world.dispatch(DAY + timedelta(hours=7))
    delivered = [r for r in world.outbox.values() if r["status"] == "sent"]
    assert len(delivered) == (0 if status == 422 else 1)
    if status != 422:
        assert sub["baseline_price_ngwee"] == 40_000 if sid == DROP else not sub["active"]


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["address", "consent"])
async def test_a_failed_lookup_retries_the_alert(world: World, on: None, broken: str) -> None:
    world.only(STOCK)
    world.tick()
    real_auth, real_profile = world.auth.admin.get_user_by_id, world.profiles["u1"]

    def address(user_id: str) -> Any:
        if broken == "address":
            raise RuntimeError("auth down")
        world.profiles.pop("u1", None)  # the consent re-read comes after the address lookup
        return real_auth(user_id)

    world.auth.admin.get_user_by_id = address
    await world.dispatch()
    assert world.sent == [] and world.row()["status"] == "pending"

    world.auth.admin.get_user_by_id, world.profiles["u1"] = real_auth, real_profile
    await world.dispatch(DAY + timedelta(hours=1))
    assert len(world.sent) == 1


@pytest.mark.asyncio
async def test_the_link_opens_the_offer_the_alert_is_about(world: World, on: None) -> None:
    world.only(DROP)
    world.tick()
    await world.dispatch()
    assert "/en/p/kettle-2l?listing=l-drop" in world.sent[0]["text"]


def _hide(world: World, lid: str, how: str) -> None:
    if how == "wholesale":
        world.listing(lid)["wholesale"] = True
    else:
        world.db.table("listing_images").rows.append(
            {"listing_id": lid, "cloudinary_public_id": "demo/kettle"}
        )


@pytest.mark.parametrize("by_email", [True, False])
@pytest.mark.parametrize("how", ["wholesale", "demo"])
@pytest.mark.parametrize(("sid", "lid"), [(DROP, "l-drop"), (STOCK, "l-stock")])
def test_no_alert_is_queued_for_a_wholesale_or_demo_offer(
    world: World, monkeypatch: pytest.MonkeyPatch, sid: str, lid: str, how: str, by_email: bool
) -> None:
    if by_email:
        monkeypatch.setenv("LISTING_ALERT_EMAILS", "true")
        monkeypatch.setenv("ALERT_UNSUBSCRIBE_SECRET", SECRET)
    sub = world.only(sid)
    _hide(world, lid, how)
    world.tick()
    assert world.outbox == {}
    assert sub["baseline_price_ngwee"] == 50_000 and sub["active"] is True


@pytest.mark.parametrize("how", ["wholesale", "demo"])
@pytest.mark.parametrize("sid", [DROP, STOCK])
@pytest.mark.asyncio
async def test_an_offer_hidden_after_queueing_is_not_emailed(
    world: World, on: None, sid: str, how: str
) -> None:
    world.only(sid)
    world.tick()
    _hide(world, "l-drop" if sid == DROP else "l-stock", how)
    await world.dispatch()
    assert (await world.dispatch(DAY)).sent == 0
    assert world.sent == []
    assert world.row()["payload"]["suppression_reason"] == "alert_no_longer_valid"


@pytest.mark.asyncio
async def test_an_offer_that_was_wholesale_for_a_while_never_quotes_that_price(
    world: World, on: None
) -> None:
    world.only(DROP)
    listing = world.listing("l-drop")
    listing.update(wholesale=True, price_ngwee=20_000)
    world.tick()
    listing.update(wholesale=False, price_ngwee=45_000)
    world.tick()
    assert (await world.dispatch()).sent == 1
    (mail,) = world.sent
    assert "K450.00" in mail["text"] and "K500.00" in mail["text"]
    assert "K200.00" not in mail["text"]


def test_a_failed_image_lookup_queues_and_changes_nothing(world: World, on: None) -> None:
    sub = world.only(DROP)
    world.broken = "listing_images"
    with pytest.raises(RuntimeError):
        world.tick()
    assert world.outbox == {}
    assert sub["baseline_price_ngwee"] == 50_000 and sub["active"] is True


@pytest.mark.asyncio
async def test_a_failed_image_lookup_at_send_time_retries(world: World, on: None) -> None:
    world.only(DROP)
    world.tick()
    world.broken = "listing_images"
    await world.dispatch()
    assert world.sent == [] and world.row()["status"] == "pending"
    world.broken = None
    await world.dispatch(DAY + timedelta(hours=1))
    assert len(world.sent) == 1


def test_every_alert_is_read_past_one_page(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    run = FakeQuery.execute

    def capped(query: FakeQuery) -> Any:
        # Like PostgREST's max_rows: one alert per read, whatever limit was asked for.
        response = run(query)
        if query.table is world.db.table(SUBS) and query.op not in {"insert", "update", "delete"}:
            response.data = response.data[:1]
        return response

    monkeypatch.setattr(FakeQuery, "execute", capped)
    monkeypatch.setattr(db_chunk, "POSTGREST_PAGE_SIZE", 1)
    result = TickResult()
    run_listing_alerts(world, now=DAY, result=result)
    assert (result.price_drop_enqueued, result.back_in_stock_enqueued) == (1, 1)
