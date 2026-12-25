"""WhatsApp engine front door: flag, limits, replay, age and what happens on failure."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from app.routers import webhooks_whatsapp as webhook
from app.services.whatsapp import engine, inbound
from app.services.whatsapp.engine import Inbound, Verdict, handle_engine_message

SENDER = "260970000001"
PHONE = "+260970000001"
MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase/migrations/20261225160000_whatsapp_engine_foundation.sql"
)


class _Query:
    def __init__(self, db: FakeDb, table: str) -> None:
        self.db, self.table = db, table
        self.wanted: dict[str, Any] = {}
        self.changes: dict[str, Any] | None = None

    def select(self, *_: Any) -> _Query:
        return self

    def limit(self, *_: Any) -> _Query:
        return self

    def update(self, changes: dict[str, Any]) -> _Query:
        self.changes = changes
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self.wanted[column] = value
        return self

    def execute(self) -> SimpleNamespace:
        if self.table == "feature_flags":
            self.db.flag_reads.append(self.wanted["flag"])
            on = self.wanted["flag"] in self.db.flags
            return SimpleNamespace(data=[{"enabled": on}])
        assert self.table == "wa_events", self.table
        found = [
            row
            for row in self.db.events
            if all(row[column] == value for column, value in self.wanted.items())
        ]
        for row in found:
            row.update(self.changes or {})
        return SimpleNamespace(data=[dict(row) for row in found])


class FakeDb:
    def __init__(self, *flags: str) -> None:
        self.flags = set(flags)
        self.flag_reads: list[str] = []
        self.events: list[dict[str, Any]] = []
        self.hits: dict[str, int] = {}
        self.rpc_names: list[str] = []
        self.broken: set[str] = set()

    def table(self, name: str) -> _Query:
        return _Query(self, name)

    def rpc(self, name: str, params: dict[str, Any]) -> Any:
        self.rpc_names.append(name)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=self._call(name, params)))

    def _call(self, name: str, params: dict[str, Any]) -> Any:
        if name in self.broken:
            raise RuntimeError(f"row with {PHONE} was refused")
        if name == "bump_rate_counter":
            key = f"{params['p_scope']}:{params['p_key']}"
            self.hits[key] = self.hits.get(key, 0) + 1
            return [{"allowed": self.hits[key] <= params["p_limit"], "retry_after_seconds": 1}]
        if name == "wa_engine_purge":
            return {"sessions": 1, "confirmations": 2, "handoffs": 0, "events": 3}
        assert name == "wa_open_event"
        if any(row["message_hash"] == params["p_message_hash"] for row in self.events):
            return {"new": False}
        row = {
            "id": f"event-{len(self.events)}",
            "message_hash": params["p_message_hash"],
            "outcome": "received",
        }
        self.events.append(row)
        return {"new": True, "event_id": row["id"], "node": "root", "state": {}, "persona": None}


def _message(
    message_id: str = "wamid.SECRETabc123", *, age: int = 0, **extra: Any
) -> dict[str, Any]:
    return {
        "from": SENDER,
        "id": message_id,
        "timestamp": str(int(time.time()) - age),
        "type": "text",
        "text": {"body": " Hi "},
        **extra,
    }


class Route:
    def __init__(self, handled: bool = True, error: Exception | None = None) -> None:
        self.seen: list[Inbound] = []
        self.handled, self.error = handled, error

    def __call__(self, message: Inbound) -> bool:
        self.seen.append(message)
        if self.error:
            raise self.error
        return self.handled


def _run(db: FakeDb, message: dict[str, Any], route: Callable[[Inbound], bool]) -> Verdict:
    return handle_engine_message(db, phone=SENDER, message=message, route=route)


def test_flag_off_reads_the_flag_and_nothing_else() -> None:
    db, route = FakeDb(), Route()
    assert _run(db, _message(), route) is Verdict.PASS
    assert (db.flag_reads, db.rpc_names, db.events, route.seen) == (["whatsapp_engine"], [], [], [])


def test_flag_on_without_menus_changes_nothing_for_the_earlier_lanes() -> None:
    db = FakeDb("whatsapp_engine")
    assert handle_engine_message(db, phone=SENDER, message=_message()) is Verdict.PASS
    assert db.events[0]["outcome"] == "pass"


def test_a_new_message_reaches_the_route_once() -> None:
    db, route = FakeDb("whatsapp_engine"), Route()
    assert _run(db, _message(), route) is Verdict.HANDLED
    assert _run(db, _message(), route) is Verdict.HANDLED
    assert len(route.seen) == 1
    seen = route.seen[0]
    assert (seen.phone, seen.text, seen.choice, seen.session["node"]) == (PHONE, "Hi", None, "root")


def test_only_a_hash_of_the_message_id_is_stored() -> None:
    db = FakeDb("whatsapp_engine")
    _run(db, _message(), Route())
    assert "wamid" not in json.dumps(db.events)
    assert re.fullmatch(r"[0-9a-f]{64}", db.events[0]["message_hash"])


@pytest.mark.parametrize(
    ("first", "again"),
    [
        (Route(handled=True), Verdict.HANDLED),
        (Route(handled=False), Verdict.PASS),
        (Route(error=RuntimeError("half done")), Verdict.STORE),
    ],
    ids=["handled", "passed", "failed"],
)
def test_a_repeat_never_reaches_the_route_again(first: Route, again: Verdict) -> None:
    db, second = FakeDb("whatsapp_engine"), Route()
    _run(db, _message(), first)
    assert _run(db, _message(), second) is again
    assert second.seen == []


def test_a_message_whose_first_run_never_finished_goes_to_a_person() -> None:
    db, route = FakeDb("whatsapp_engine"), Route()
    _run(db, _message(), Route())
    db.events[0]["outcome"] = "received"
    assert _run(db, _message(), route) is Verdict.STORE
    assert route.seen == []


@pytest.mark.parametrize(
    "message", [_message(age=601), _message(age=-400), _message(timestamp=None)]
)
def test_an_old_or_undated_message_triggers_no_action(message: dict[str, Any]) -> None:
    db, route = FakeDb("whatsapp_engine"), Route()
    assert _run(db, message, route) is Verdict.STORE
    assert route.seen == [] and db.events[0]["outcome"] == "store"


def test_the_31st_message_in_a_minute_is_dropped_and_logged_masked(
    caplog: pytest.LogCaptureFixture,
) -> None:
    db, route = FakeDb("whatsapp_engine"), Route()
    with caplog.at_level(logging.INFO):
        for number in range(31):
            assert _run(db, _message(f"wamid.{number}"), route) is Verdict.HANDLED
    assert len(route.seen) == len(db.events) == 30
    assert "over_limit to=***0001" in caplog.text
    assert SENDER not in caplog.text


def test_the_201st_message_in_a_day_is_dropped() -> None:
    db, route = FakeDb("whatsapp_engine"), Route()
    db.hits[f"whatsapp_engine_day:{PHONE}"] = 200
    assert _run(db, _message(), route) is Verdict.HANDLED
    assert route.seen == []


@pytest.mark.parametrize("broken", ["bump_rate_counter", "wa_open_event"])
def test_when_the_engine_cannot_start_the_earlier_lanes_still_run(
    broken: str, caplog: pytest.LogCaptureFixture
) -> None:
    db, route = FakeDb("whatsapp_engine"), Route()
    db.broken.add(broken)
    assert _run(db, _message(), route) is Verdict.PASS
    assert route.seen == []
    assert "RuntimeError" in caplog.text and SENDER not in caplog.text


def test_a_failing_handler_hands_over_to_a_person_and_logs_no_phone(
    caplog: pytest.LogCaptureFixture,
) -> None:
    db = FakeDb("whatsapp_engine")
    verdict = _run(db, _message(), Route(error=RuntimeError(f"bad row {PHONE} wamid.SECRET")))
    assert verdict is Verdict.STORE
    assert db.events[0]["outcome"] == "error"
    assert SENDER not in caplog.text and "SECRET" not in caplog.text


@pytest.mark.parametrize("message", [_message(id=None), _message(id="")])
def test_a_message_without_an_id_is_left_to_the_earlier_lanes(message: dict[str, Any]) -> None:
    db = FakeDb("whatsapp_engine")
    assert _run(db, message, Route()) is Verdict.PASS
    assert db.events == []


@pytest.mark.parametrize(
    ("extra", "choice"),
    [
        ({"interactive": {"type": "button_reply", "button_reply": {"id": "a"}}}, "a"),
        ({"interactive": {"type": "list_reply", "list_reply": {"id": "b"}}}, "b"),
        ({"button": {"payload": "c", "text": "Yes"}}, "c"),
        ({"interactive": "odd"}, None),
    ],
)
def test_taps_are_read(extra: dict[str, Any], choice: str | None) -> None:
    assert engine.read_choice(_message(**extra)) == choice


def test_the_database_functions_take_the_arguments_we_send() -> None:
    sql = MIGRATION.read_text("utf-8")
    signature = sql[sql.index("function public.wa_open_event(") :].split(")", 1)[0]
    assert re.findall(r"\bp_\w+", signature) == [
        "p_message_hash",
        "p_phone",
        "p_message_type",
        "p_sent_at",
    ]


def test_purge_counts_rows_and_survives_missing_tables() -> None:
    db = FakeDb()
    assert engine.purge_engine_rows(db) == 6
    db.broken.add("wa_engine_purge")
    assert engine.purge_engine_rows(db) == 0


# --- inside the webhook -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("verdict", "vendor_runs", "stored", "auto_reply"),
    [
        (Verdict.HANDLED, False, False, None),
        (Verdict.PASS, True, True, True),
        (Verdict.STORE, False, True, False),
    ],
)
def test_the_webhook_follows_the_verdict(
    monkeypatch: pytest.MonkeyPatch,
    verdict: Verdict,
    vendor_runs: bool,
    stored: bool,
    auto_reply: bool | None,
) -> None:
    calls: dict[str, Any] = {}

    def vendor(*_: Any, **__: Any) -> bool:
        calls["vendor"] = True
        return False

    def store(*_: Any, **kwargs: Any) -> str:
        calls["auto_reply"] = kwargs["auto_reply"]
        return "stored"

    monkeypatch.setattr(engine, "handle_engine_message", lambda *_, **__: verdict)
    monkeypatch.setattr(inbound, "handle_vendor_whatsapp", vendor)
    monkeypatch.setattr(webhook, "handle_inbound_message", store)
    monkeypatch.setattr(webhook, "_resolve_unique_profile_by_phone", lambda *_: None)

    webhook._process_messages(object(), [_message()])

    assert calls.get("vendor", False) is vendor_runs
    assert ("auto_reply" in calls) is stored
    assert calls.get("auto_reply") is auto_reply


def test_stop_is_applied_before_the_engine_sees_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: Any, **__: Any) -> Verdict:
        raise AssertionError("the engine must not see STOP")

    monkeypatch.setattr(engine, "handle_engine_message", never)
    monkeypatch.setattr(webhook, "_handle_opt_keyword", lambda *_, **__: True)
    webhook._process_messages(object(), [_message(age=5000, text={"body": "STOP"})])
