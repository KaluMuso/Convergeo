"""Run consent, shop commands and signup information through the webhook together."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from app.routers.webhooks_whatsapp import _process_messages
from app.services.whatsapp import join
from tests.test_wa_vendor_menu import OWNER_ID, PHONE, _Client, _Query, _world
from tests.test_wa_webhook import InMemoryStore


class _Counters(_Query):
    def delete(self) -> _Counters:
        return self

    def lt(self, column: str, value: str) -> Any:
        matches = super().execute().data
        records = self._world["rate_counters"]
        records[:] = [r for r in records if r not in matches or r[column] >= value]
        return SimpleNamespace(execute=lambda: None)

    def upsert(self, row: dict[str, Any], **kwargs: Any) -> Any:
        records = self._world["rate_counters"]
        assert kwargs == {"on_conflict": "scope,key,window_start", "ignore_duplicates": True}
        new = (
            []
            if any(
                r["key"] == row["key"] and r["window_start"] == row["window_start"] for r in records
            )
            else [row]
        )
        records.extend(new)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=new))


class Store(_Client):
    def __init__(self) -> None:
        super().__init__(_world(menu=True))
        self.consent = InMemoryStore()
        self.world["rate_counters"] = []
        self.world["whatsapp_vendor_numbers"] = []
        self.world["feature_flags"].append({"flag": "wa_join_info", "enabled": True})
        self.sent: list[dict[str, Any]] = []
        self.status = 200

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
    monkeypatch.setenv("WHATSAPP_TOKEN", "test")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")

    def post(url: str, **kwargs: Any) -> httpx.Response:
        db.sent.append(kwargs["json"])
        return httpx.Response(db.status)

    monkeypatch.setattr(httpx, "post", post)
    return db


@pytest.mark.parametrize("word", ["JOIN", " sell! ", "Vendor."])
def test_join_words_and_redelivery(store: Store, word: str) -> None:
    store.receive(word, "same")
    store.receive(word, "same")
    assert len(store.sent) == 1
    payload = store.sent[0]
    assert payload["type"] == "interactive" and payload["interactive"]["type"] == "list"
    options = payload["interactive"]["action"]["sections"][0]["rows"]
    assert [r["title"] for r in options] == [
        "Shop or market",
        "Services",
        "Events",
        "Wholesale or maker",
        "Delivery",
    ]
    assert len({r["id"] for r in options}) == 5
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
    kind = ("shop", "services", "events", "wholesale", "delivery")[option - 1]
    store.receive(f"JOIN {kind.upper()}", "typed")
    assert len(store.sent) == 2 and store.sent[0] == store.sent[1]
    reply = store.sent[0]["interactive"]
    assert reply["type"] == "cta_url"
    line, warning = reply["body"]["text"].splitlines()
    assert warning == "Send ID photos only on the website, never on WhatsApp."
    assert reply["action"] == {
        "name": "cta_url",
        "parameters": {
            "display_text": "Register",
            "url": f"https://vendor.vergeo5.com/en/signup?type={kind}&src=whatsapp",
        },
    }
    if option in {2, 3}:
        if live:
            assert "Bookings are open." in line
        else:
            assert line == (
                "You can register and do your ID check now. Bookings are not open yet. "
                "We will tell you when they are."
            )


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


def test_tap_uses_issued_id_once(store: Store) -> None:
    store.receive("join", "list")
    options = store.sent[0]["interactive"]["action"]["sections"][0]["rows"]
    tap = {
        "id": "tap",
        "from": PHONE,
        "timestamp": str(int(time.time())),
        "type": "interactive",
        "interactive": {
            "type": "list_reply",
            "list_reply": {"id": options[1]["id"], "title": "ignore"},
        },
    }
    _process_messages(store, [tap, tap])
    assert len(store.sent) == 2
    assert store.sent[1]["interactive"]["action"]["parameters"] == {
        "display_text": "Register",
        "url": "https://vendor.vergeo5.com/en/signup?type=services&src=whatsapp",
    }
    store.receive("join services", "typed")
    assert store.sent[1] == store.sent[2]


def test_unknown_start_clears_only_older_stop(store: Store) -> None:
    store.receive("stop", "stop", 30)
    store.receive("start", "older", 40)
    store.receive("join", "blocked")
    assert not store.sent
    store.receive("start", "newer", 20)
    store.receive("join services", "allowed")
    assert len(store.sent) == 1
    store.receive("stop", "new-stop", 10)
    store.receive("start", "newer", 20)
    store.receive("join", "blocked-again")
    assert len(store.sent) == 1


def test_rejected_list_falls_back_once(store: Store) -> None:
    store.status = 400
    store.receive("sell", "same")
    store.receive("sell", "same")
    assert [msg["type"] for msg in store.sent] == ["interactive", "text"]
    assert store.sent[1]["text"]["body"] == (
        "Welcome to Convergeo. What do you do? 1 Shop or market 2 Services 3 Events "
        "4 Wholesale or maker 5 Delivery"
    )
    store.receive("JOIN 2", "final")
    assert len(store.sent) == 3


@pytest.mark.parametrize("status", [408, 500, 503])
def test_uncertain_send_does_not_double_bill(store: Store, status: int) -> None:
    store.status = status
    store.receive("join", "request")
    store.receive("join", "request")
    assert len(store.sent) == 1


@pytest.mark.parametrize("failure", [httpx.ReadTimeout, RuntimeError])
def test_meta_error_is_isolated(
    store: Store, monkeypatch: pytest.MonkeyPatch, failure: type[Exception]
) -> None:
    calls = []

    def fail(*args: Any, **kwargs: Any) -> None:
        calls.append(1)
        raise failure("provider error")

    monkeypatch.setattr(httpx, "post", fail)
    store.receive("join", "same")
    store.receive("join", "same")
    assert len(calls) == 1


def test_database_error_does_not_abort_batch(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    original = store.table

    def table(name: str) -> Any:
        if name == "rate_counters":
            raise RuntimeError("unavailable")
        return original(name)

    with monkeypatch.context() as patch:
        patch.setattr(store, "table", table)
        store.receive("stop", "stop")
        store.receive("start", "start")
        store.receive("join services", "join")
    assert not store.sent
    store.receive("sell", "next")
    assert len(store.sent) == 1


def test_connection_failure_uses_one_text(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    def post(url: str, **kwargs: Any) -> httpx.Response:
        store.sent.append(kwargs["json"])
        if len(store.sent) == 1:
            raise httpx.ConnectError("no connection")
        return httpx.Response(200)

    monkeypatch.setattr(httpx, "post", post)
    store.receive("vendor", "v")
    store.receive("vendor", "v")
    assert [msg["type"] for msg in store.sent] == ["interactive", "text"]


def test_tap_cannot_supply_url_parameters(store: Store) -> None:
    message = {
        "from": PHONE,
        "id": "unexpected",
        "timestamp": str(int(time.time())),
        "interactive": {
            "type": "list_reply",
            "list_reply": {"id": "join:shop&name=person", "title": "Shop or market"},
        },
    }
    _process_messages(store, [message])
    assert not store.sent


def test_next_message_in_batch_survives_database_failure(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = store.table

    def fail_once(name: str) -> Any:
        if name == "rate_counters":
            monkeypatch.setattr(store, "table", original)
            raise RuntimeError("unavailable")
        return original(name)

    monkeypatch.setattr(store, "table", fail_once)
    message = {"from": PHONE, "timestamp": str(int(time.time()))}
    _process_messages(
        store,
        [
            {**message, "id": "a", "text": {"body": "join"}},
            {**message, "id": "b", "text": {"body": "join 1"}},
        ],
    )
    assert [msg["interactive"]["type"] for msg in store.sent] == ["cta_url"]


@pytest.fixture
def answers(store: Store, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("WHATSAPP_JOIN_FLOW_ID", "12345")
    store.world["feature_flags"].append({"flag": "wa_join_form", "enabled": True})
    store.receive("JOIN", "launch")
    store.receive("JOIN", "launch")
    assert len(store.sent) == 1
    flow = store.sent[0]["interactive"]
    params = flow["action"]["parameters"]
    assert flow["type"] == "flow" and params["flow_id"] == "12345"
    assert params["flow_action_payload"] == {"screen": "START"}
    return dict(flow_token=params["flow_token"], kind="shop", town="Kitwe", offer="Repairs")


def _finish(store: Store, raw: str, mid: str = "finish") -> None:
    _process_messages(
        store,
        [
            {
                "from": PHONE,
                "id": mid,
                "timestamp": str(int(time.time())),
                "type": "interactive",
                "interactive": {"type": "nfm_reply", "nfm_reply": {"response_json": raw}},
            }
        ],
    )


@pytest.mark.parametrize("kind", list(join._OPTIONS))
def test_finish_once(store: Store, answers: dict[str, Any], kind: str) -> None:
    answers["kind"] = kind
    _finish(store, json.dumps(answers))
    _finish(store, json.dumps(answers))
    _finish(store, json.dumps({**answers, "kind": "events"}), "again")
    assert len(store.sent) == 2
    reply = store.sent[1]["interactive"]
    assert reply["type"] == "cta_url"
    assert reply["action"]["parameters"] == {
        "display_text": "Register",
        "url": f"https://vendor.vergeo5.com/en/signup?type={kind}&src=whatsapp-form",
    }
    assert not store.consent.inbound and not store.consent.outbox
    for value in ("Kitwe", "Repairs", answers["flow_token"]):
        assert value not in str(store.world["rate_counters"]) + str(reply)


def test_bad_completion(store: Store, answers: dict[str, Any]) -> None:
    raw = json.dumps(answers)
    for bad in (
        "{",
        "[]",
        "{}",
        '{"town":"Other",' + raw[1:],
        raw.replace("Kitwe", "Unknown"),
        raw.replace("Repairs", "repairs"),
        raw.replace("shop", "shop&x=y"),
        raw.replace("join:form:", "join:form:x"),
        json.dumps({**answers, "url": "unexpected"}),
        json.dumps({**answers, "town": []}),
    ):
        _finish(store, bad)
    assert len(store.sent) == 1 and not store.consent.inbound
    _finish(store, raw)
    assert len(store.sent) == 2


@pytest.mark.parametrize("guard", ["stop", "disabled", "missing", "allowlist", "limit"])
def test_completion_guard(
    store: Store, answers: dict[str, Any], monkeypatch: pytest.MonkeyPatch, guard: str
) -> None:
    if guard == "stop":
        store.receive("stop", "stop")
    elif guard == "disabled":
        store.world["feature_flags"].pop()
    elif guard == "missing":
        monkeypatch.delenv("WHATSAPP_JOIN_FLOW_ID")
    elif guard == "allowlist":
        monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "+260971000098")
    else:
        monkeypatch.setattr(join, "bump_rate_counter", lambda **kwargs: (False, 0))
    _finish(store, json.dumps(answers))
    assert len(store.sent) == 1


def test_form_config(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_JOIN_FLOW_ID", "123")
    store.receive("join", "missing")
    store.world["feature_flags"].append({"flag": "wa_join_form", "enabled": False})
    store.receive("join", "off")
    store.world["feature_flags"][-1]["enabled"] = True
    monkeypatch.delenv("WHATSAPP_JOIN_FLOW_ID")
    store.receive("join", "no-id")
    assert [m["interactive"]["type"] for m in store.sent] == ["list"] * 3


@pytest.mark.parametrize("status", [400, 500])
def test_launch_failure(store: Store, answers: dict[str, Any], status: int) -> None:
    store.status = status
    store.receive("join", "new")
    assert [m["interactive"]["type"] for m in store.sent[1:]] == (
        ["flow", "list"] if status == 400 else ["flow"]
    )
    _finish(store, json.dumps(answers))
    _finish(store, json.dumps(answers))
    assert sum(m["interactive"]["type"] == "cta_url" for m in store.sent) == 1


def test_form_contract() -> None:
    form = json.loads((Path(__file__).parents[1] / "app/data/whatsapp_join_form.json").read_text())
    assert form["version"] == "7.3" and "data_api_version" not in form
    start, details, summary = [s["layout"]["children"] for s in form["screens"]]
    for field, options in (
        (start[0], set(join._OPTIONS)),
        (details[1], join._OFFERS),
        (details[2], join._TOWNS),
    ):
        assert field["required"] and {v["id"] for v in field["data-source"]} == options
    assert summary[-1]["on-click-action"]["name"] == "complete"
    for kind in join._OPTIONS:
        case = summary[-2]["cases"][kind]
        assert (
            f"[Register](https://vendor.vergeo5.com/en/signup?type={kind}&src=whatsapp-form)"
            == case[-1]["text"]
        )
        assert ("Bookings are not open yet" in str(case)) == (kind in join._LIVE)
