"""Run consent, shop commands and signup information through the webhook together."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

import pytest
from app.routers.webhooks_whatsapp import _process_messages
from app.services.whatsapp import join
from tests.test_wa_vendor_menu import OWNER_ID, PHONE, _Client, _Query, _world
from tests.test_wa_webhook import InMemoryStore


class _Counters(_Query):
    def upsert(self, row: dict[str, Any], **kwargs: Any) -> Any:
        records = self._world["rate_counters"]
        assert kwargs == {"on_conflict": "scope,key,window_start", "ignore_duplicates": True}
        new = [] if any(r["key"] == row["key"] for r in records) else [row]
        records.extend(new)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=new))


class Store(_Client):
    def __init__(self) -> None:
        super().__init__(_world(menu=True))
        self.consent = InMemoryStore()
        self.world["rate_counters"] = []
        self.world["whatsapp_vendor_numbers"] = []
        self.world["feature_flags"].append({"flag": "wa_join_info", "enabled": True})
        self.sent: list[str] = []

    def table(self, name: str) -> Any:
        if name == "rate_counters":
            return _Counters(name, self.world)
        if name in {"profiles", "whatsapp_inbound_messages", "notification_outbox"}:
            return self.consent.table(name)
        return super().table(name)

    def receive(self, text: str, mid: str, age: int = 0, phone: str = PHONE) -> None:
        _process_messages(
            self,
            [
                {
                    "from": phone,
                    "id": mid,
                    "timestamp": str(int(time.time()) - age),
                    "text": {"body": text},
                }
            ],
        )


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    db = Store()
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "test-only")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)
    monkeypatch.setattr(join, "send_text_reply", lambda number, body: db.sent.append(body))
    return db


@pytest.mark.parametrize("word", ["JOIN", " sell! ", "Vendor."])
def test_join_words_and_redelivery(store: Store, word: str) -> None:
    store.receive(word, "same")
    store.receive(word, "same")
    assert store.sent == [
        "Welcome to Convergeo. What do you do? 1 Shop or market 2 Services 3 Events "
        "4 Wholesale or maker 5 Delivery"
    ]
    assert not store.consent.inbound and not store.consent.outbox
    assert PHONE[1:] not in str(store.pending.hits) + str(store.world["rate_counters"])


@pytest.mark.parametrize("option", range(1, 6))
@pytest.mark.parametrize("live", [False, True])
def test_choices(store: Store, option: int, live: bool) -> None:
    store.world["feature_flags"].extend(
        [
            {"flag": "services_live", "enabled": live if option == 2 else not live},
            {"flag": "events_live", "enabled": live if option == 3 else not live},
        ]
    )
    store.receive(f" JOIN   {option}!", "choice")
    line, warning, url = store.sent[0].splitlines()
    assert warning == "Send ID photos only in the app, never on WhatsApp."
    assert url == "https://vendor.vergeo5.com/en/signup"
    if option in {2, 3}:
        if live:
            assert "Bookings are open." in line
        else:
            assert line == "You can register now. We will tell you when bookings open."


def test_limit_per_number(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    for i in range(6):
        store.receive("join", str(i))
        store.receive("join", str(i))
    assert len(store.sent) == 5
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "*")
    store.receive("sell", "second", phone="+260971000098")
    assert len(store.sent) == 6


def test_unknown_stop_and_photos(store: Store) -> None:
    store.receive("STOP!", "stop")
    store.receive("join", "a")
    store.receive("vendor", "b")
    assert not store.sent
    assert PHONE[1:] not in str(store.world["rate_counters"])
    assert not join.handle_join(
        store, phone=PHONE, message={"image": {"caption": "JOIN", "id": "media"}}, secret="test"
    )


def test_off_missing_hi_and_disallowed(store: Store) -> None:
    store.receive("join", "disallowed", phone="+260971000098")
    store.receive("join", "stale", age=700)
    store.receive("HI", "hi")
    store.world["feature_flags"][-1]["enabled"] = False
    store.receive("join", "off")
    store.world["feature_flags"].pop()
    store.receive("join 1", "missing")
    assert not store.sent and not store.world["rate_counters"]


def test_unlinked_profile_stop(store: Store) -> None:
    store.consent.seed_profile(profile_id=OWNER_ID, phone=PHONE)
    store.receive("STOP", "stop", 10)
    store.receive("join 2", "blocked")
    assert not store.sent


@pytest.mark.parametrize("stop_first", [True, False])
def test_shop_start_restores_consent_before_menu(store: Store, stop_first: bool) -> None:
    store.world["whatsapp_vendor_numbers"] = _world(menu=True)["whatsapp_vendor_numbers"]
    store.consent.seed_profile(
        profile_id=OWNER_ID, phone=PHONE, notif_prefs={"whatsapp": stop_first}
    )
    profile = store.consent.profiles[OWNER_ID]
    profile["whatsapp_opt_in_at"] = "2026-01-01T00:00:00Z"
    if stop_first:
        store.receive("STOP", "stop", 20)
    assert not profile["notif_prefs"]["whatsapp"]
    store.receive("START", "start", 10)
    store.receive("START", "start", 10)
    assert profile["notif_prefs"]["whatsapp"] and profile["whatsapp_opt_in_at"]
    assert "start" in store.consent.inbound

    def menus() -> int:
        return sum(row["template"] == "wa_session_text" for row in store.consent.outbox.values())

    assert menus() == 0
    store.receive("HI", "hi")
    assert menus() == 1
    store.receive("START", "menu")
    store.receive("vendor", "vendor")
    store.receive("join", "join")
    store.receive("sell", "sell")
    assert menus() == 3
    assert not store.sent


def test_missing_opt_in_evidence_uses_normal_start(store: Store) -> None:
    store.world["whatsapp_vendor_numbers"] = _world(menu=True)["whatsapp_vendor_numbers"]
    store.consent.seed_profile(profile_id=OWNER_ID, phone=PHONE)
    store.receive("START", "new")
    assert store.consent.profiles[OWNER_ID]["whatsapp_opt_in_at"]
    assert "new" in store.consent.inbound
    assert all(row["template"] != "wa_session_text" for row in store.consent.outbox.values())
