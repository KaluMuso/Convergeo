"""Vendor WhatsApp menu stays silent unless its flag and the allowlist are on."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

import pytest
from app.routers.webhooks_whatsapp import _process_messages
from app.services.orders.state import OrderStatus, OrderTransitionError, resolve_transition
from app.services.whatsapp import confirm
from app.services.whatsapp.confirm import parse_confirmation
from app.services.whatsapp.confirmations import handle_confirmation
from app.services.whatsapp.inbound import handle_vendor_whatsapp
from app.services.whatsapp.reply import session_allowed
from app.services.whatsapp.vendor_menu import handle_vendor_menu
from postgrest.exceptions import APIError
from tests.test_wa_safeguards import FakeDb

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
ORDER_ID = "33333333-3333-4333-8333-333333333333"
PHONE = "+260971000099"


class _Resp:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Query:
    def __init__(self, table: str, world: dict[str, list[dict[str, Any]]]) -> None:
        self._table = table
        self._world = world
        self._filters: list[tuple[str, Any]] = []
        self._limit: int | None = None
        self._offset = 0
        self._order: str | None = None
        self._single = False
        self._lte: tuple[str, int] | None = None

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append((column, value))
        return self

    def lte(self, column: str, value: int) -> _Query:
        self._lte = column, value
        return self

    def in_(self, column: str, values: list[str]) -> _Query:
        self._filters.append((column, set(values)))
        return self

    def is_(self, column: str, _null: str) -> _Query:
        self._filters.append((column, None))
        return self

    def range(self, start: int, end: int) -> _Query:
        self._offset = start
        self._limit = end + 1
        return self

    def limit(self, count: int) -> _Query:
        self._limit = count
        return self

    def order(self, column: str, **_k: Any) -> _Query:
        self._order = column
        return self

    def maybe_single(self) -> _Query:
        self._single = True
        return self

    def execute(self) -> _Resp:
        rows = list(self._world.get(self._table, []))
        for column, expected in self._filters:
            if column == "products.status":
                rows = [r for r in rows if (r.get("products") or {}).get("status") == expected]
            elif isinstance(expected, set):
                rows = [row for row in rows if row.get(column) in expected]
            else:
                rows = [row for row in rows if row.get(column) == expected]
        if self._lte:
            key, maximum = self._lte
            rows = [r for r in rows if r.get(key) is not None and r[key] <= maximum]
        if self._order:
            column_name = self._order
            rows.sort(key=lambda row: str(row.get(column_name) or ""))
        rows = rows[self._offset : self._limit]
        if self._single:
            return _Resp(rows[0] if rows else None)  # type: ignore[arg-type]
        return _Resp(rows)


class _Client:
    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world
        self.inserts: list[dict[str, Any]] = []
        self.pending = FakeDb()

    def table(self, name: str) -> Any:
        if name == "notification_outbox":
            return _Insert(self)
        if name == "whatsapp_pending_actions":
            return self.pending.table(name)
        return _Query(name, self.world)

    def rpc(self, name: str, params: dict[str, Any]) -> Any:
        return self.pending.rpc(name, params)


class _Insert:
    def __init__(self, client: _Client) -> None:
        self._client = client
        self._row: dict[str, Any] = {}

    def insert(self, row: dict[str, Any]) -> _Insert:
        self._row = row
        return self

    def execute(self) -> _Resp:
        if any(r["dedupe_key"] == self._row["dedupe_key"] for r in self._client.inserts):
            raise APIError({"code": "23505", "message": "duplicate", "details": "", "hint": ""})
        self._client.inserts.append(self._row)
        return _Resp([self._row])


def _world(*, menu: bool) -> dict[str, list[dict[str, Any]]]:
    return {
        "feature_flags": [{"flag": "wa_vendor_menu", "enabled": menu}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "whatsapp_vendor_numbers": [{"vendor_id": VENDOR_ID, "phone": PHONE, "revoked_at": None}],
        "vendors": [
            {
                "id": VENDOR_ID,
                "owner_user_id": OWNER_ID,
                "status": "active",
                "kyc_tier": 1,
            }
        ],
        "orders": [
            {
                "id": ORDER_ID,
                "vendor_id": VENDOR_ID,
                "customer_id": "44444444-4444-4444-8444-444444444444",
                "status": "placed",
                "fulfilment": "pickup",
                "delivery_fee_ngwee": 500,
                "order_items": [{"qty": 2, "unit_price_ngwee": 4000}],
            }
        ],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)


def test_flag_off_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=False))
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m1") is False
    assert client.inserts == []


def test_hi_queues_the_menu_when_the_flag_and_allowlist_are_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m2") is True
    assert client.inserts[0]["template"] == "wa_session_text"
    assert "ORDERS" in client.inserts[0]["payload"]["body"]
    assert client.inserts[0]["payload"]["to"] == PHONE


def test_stranger_gets_nothing_even_when_the_flag_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    assert (
        handle_vendor_menu(client, phone="+260971000098", text="orders", inbound_message_id="m3")
        is False
    )
    assert client.inserts == []


def _wire(monkeypatch: pytest.MonkeyPatch, client: _Client) -> dict[str, list[Any]]:
    """Run the real route helper; stub only the database-script and notify edges."""
    seen: dict[str, list[Any]] = {"notices": [], "pins": []}
    module = "app.routers.vendor_orders"

    def _transition(**kwargs: Any) -> Any:
        row = client.world["orders"][0]
        result = resolve_transition(
            from_status=OrderStatus(row["status"]),
            event=kwargs["event"],
            actor_role=kwargs["actor_role"],
            fulfilment=row["fulfilment"],
        )
        if not result.permitted:
            raise OrderTransitionError(
                code="order.bad_step",
                message="no",
                http_status=409,
                from_status=OrderStatus(row["status"]),
                event=kwargs["event"],
                actor_role=kwargs["actor_role"],
            )
        before = OrderStatus(row["status"])
        assert result.to_status is not None
        row["status"] = result.to_status.value
        return SimpleNamespace(
            from_status=before, to_status=result.to_status, event=kwargs["event"]
        )

    monkeypatch.setattr(f"{module}.transition_order", _transition)
    monkeypatch.setattr(f"{module}._is_paid_order", lambda *_a: True)
    monkeypatch.setattr(f"{module}.courier_dispatch_owns_shipping", lambda *_a: False)
    monkeypatch.setattr(
        f"{module}._enqueue_status_notification",
        lambda *_a, **kw: seen["notices"].append(kw["to_status"]),
    )
    monkeypatch.setattr(
        f"{module}._announce_ready_for_pickup",
        lambda *_a, **kw: seen["pins"].append(kw["order_row"]["id"]),
    )
    return seen


_VENDOR = {"vendor_id": VENDOR_ID, "owner_user_id": OWNER_ID}


def _code(client: _Client) -> str:
    body = client.inserts[-1]["payload"]["body"]
    return str(body.split("Reply YES ")[1][:4])


def _yes(client: _Client, message_id: str) -> None:
    assert handle_confirmation(
        client,
        vendor=_VENDOR,
        phone=PHONE,
        text=f"YES {_code(client)}",
        inbound_message_id=message_id,
    )


def _command(client: _Client, text: str, message_id: str) -> None:
    """Send a command, then confirm it."""
    assert handle_vendor_menu(client, phone=PHONE, text=text, inbound_message_id=message_id)
    _yes(client, f"{message_id}-yes")


def test_accept_pack_ready_runs_the_app_route_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    seen = _wire(monkeypatch, client)
    for index, verb in enumerate(("accept", "pack", "ready")):
        _command(client, f"{verb} 33333333", f"m{index}")
    assert client.world["orders"][0]["status"] == "ready"
    # "confirmed" has its own buyer message, queued with the saved change, so no status row.
    # A pickup "ready" has its own message too (the pickup code), so no status row either.
    assert seen["notices"] == ["processing"]
    assert seen["pins"] == [ORDER_ID]


def test_ready_before_pack_is_refused_and_issues_no_pin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    client.world["orders"][0]["status"] = "confirmed"
    seen = _wire(monkeypatch, client)
    _command(client, "ready 33333333", "m9")
    assert client.world["orders"][0]["status"] == "confirmed"
    assert seen["pins"] == []
    assert "cannot take that step" in client.inserts[-1]["payload"]["body"]


def test_every_open_order_can_be_matched_past_the_shown_ten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    newest = client.world["orders"][0]
    newest["created_at"] = "2026-12-20"
    older = [
        {**newest, "id": f"{n:08d}-0000-4000-8000-000000000000", "created_at": f"2026-12-{n:02d}"}
        for n in range(1, 13)
    ]
    client.world["orders"] = [newest, *older]
    handle_vendor_menu(client, phone=PHONE, text="orders", inbound_message_id="m5")
    body = client.inserts[-1]["payload"]["body"]
    assert "00000001" in body and "33333333" not in body
    assert "3 more in the app." in body
    client.world["orders"] = [newest, *older]
    seen = _wire(monkeypatch, client)
    _command(client, "accept 33333333", "m6")
    assert seen["notices"] == []  # the accept message comes with the saved change itself


def test_orders_total_is_items_plus_delivery_from_real_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``orders`` has no total column; selecting one fails the whole query."""
    _allow(monkeypatch)
    selected: list[str] = []

    def _select(self: _Query, columns: str, **_k: Any) -> _Query:
        if self._table == "orders":
            selected.append(columns)
        return self

    monkeypatch.setattr(_Query, "select", _select)
    client = _Client(_world(menu=True))
    handle_vendor_menu(client, phone=PHONE, text="orders", inbound_message_id="m7")
    assert "total_ngwee" not in selected[0]
    assert "K85.00" in client.inserts[-1]["payload"]["body"]


def test_a_command_alone_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    seen = _wire(monkeypatch, client)
    assert handle_vendor_menu(client, phone=PHONE, text="accept 33333333", inbound_message_id="a1")
    assert client.world["orders"][0]["status"] == "placed"
    assert seen["notices"] == []
    code = _code(client)
    assert parse_confirmation(f"YES {code}") == code
    wrong = f"{(int(code) + 1) % 10_000:04d}"
    handle_confirmation(
        client, vendor=_VENDOR, phone=PHONE, text=f"YES {wrong}", inbound_message_id="a2"
    )
    assert client.world["orders"][0]["status"] == "placed"
    assert "wrong or has expired" in client.inserts[-1]["payload"]["body"]


def test_a_second_yes_repeats_the_answer_and_runs_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    seen = _wire(monkeypatch, client)
    handle_vendor_menu(client, phone=PHONE, text="accept 33333333", inbound_message_id="r1")
    code = _code(client)
    for inbound in ("r2", "r3"):
        handle_confirmation(
            client, vendor=_VENDOR, phone=PHONE, text=f"YES {code}", inbound_message_id=inbound
        )
    assert seen["notices"] == []  # the accept message comes with the saved change itself
    result, repeat = (row["payload"]["body"] for row in client.inserts[-2:])
    assert result in repeat and "Do not send the command again" in repeat
    assert "wrong or has expired" not in repeat


def test_the_losing_worker_cannot_take_the_results_reply_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Same delivery on two workers: the loser answers before the winner does."""
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    _wire(monkeypatch, client)
    handle_vendor_menu(client, phone=PHONE, text="accept 33333333", inbound_message_id="w1")
    code = _code(client)
    pending = confirm.take_pending(client, vendor_id=VENDOR_ID, phone=PHONE, code=code)
    assert pending is not None  # the winner holds the action and has not replied
    handle_confirmation(
        client, vendor=_VENDOR, phone=PHONE, text=f"YES {code}", inbound_message_id="w2"
    )
    loser = client.inserts[-1]
    assert "Do not send the command again" in loser["payload"]["body"]
    assert "w2:repeat" in loser["dedupe_key"]


def test_flag_turned_off_before_yes_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    seen = _wire(monkeypatch, client)
    handle_vendor_menu(client, phone=PHONE, text="accept 33333333", inbound_message_id="b1")
    client.world["feature_flags"][0]["enabled"] = False
    _yes(client, "b2")
    assert seen["notices"] == []
    assert "switched off" in client.inserts[-1]["payload"]["body"]


def _inbound(client: _Client, text: str, message_id: str, age_seconds: int = 0) -> bool:
    message = {
        "id": message_id,
        "timestamp": str(int(time.time()) - age_seconds),
        "text": {"body": text},
    }
    return handle_vendor_whatsapp(client, phone=PHONE.lstrip("+"), message=message)


def test_dispatch_confirms_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    seen = _wire(monkeypatch, client)
    assert _inbound(client, "accept 33333333", "c1")
    assert _inbound(client, f"yes {_code(client)}", "c2")
    assert seen["notices"] == []  # the accept message comes with the saved change itself


def test_dispatch_ignores_stale_unbound_and_flags_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    assert _inbound(client, "orders", "d1", age_seconds=601) is False
    client.world["whatsapp_vendor_numbers"] = []
    assert _inbound(client, "orders", "d2") is False
    off = _Client(_world(menu=False))
    assert _inbound(off, "orders", "d3") is False
    assert off.pending.hits == {}
    assert client.inserts == [] and off.inserts == []


@pytest.mark.parametrize("word", ["hi", "hello", "menu", "start", "help", "vendor", "shop"])
def test_menu_words(monkeypatch: pytest.MonkeyPatch, word: str) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    message = {
        "from": PHONE,
        "id": "greeting",
        "timestamp": str(int(time.time())),
        "text": {"body": f"  {word.upper()} !?  "},
    }
    _process_messages(client, [message, message])
    assert len(client.inserts) == 1
    body = client.inserts[0]["payload"]["body"]
    assert "1. TODAY" in body and "9. SHOP" not in body


@pytest.mark.parametrize(
    ("word", "number", "expected"),
    [
        ("today", "1", "Accept (1) 33333333"),
        ("orders", "2", "33333333"),
        ("order   33333333", "3 33333333", "2 × Flour"),
        ("low", "4", "Rice: 3 left"),
        ("drafts", "5", "Beans: unfinished"),
        ("accept 33333333", "6 33333333", "YES"),
        ("pack 33333333", "7 33333333", "YES"),
        ("ready 33333333", "8 33333333", "YES"),
    ],
)
def test_menu_switch_and_numbers(
    monkeypatch: pytest.MonkeyPatch, word: str, number: str, expected: str
) -> None:
    _allow(monkeypatch)
    for text in (word.upper() + "...", number):
        for enabled in (True, False):
            world = _world(menu=enabled)
            order = world["orders"][0]
            order["order_items"][0]["title_snapshot"] = "Flour"
            order.update(
                customer_name="Secret",
                phone="Secret",
                address="Secret",
                bank="Secret",
                payout="Secret",
            )
            world["vendor_listings"] = [
                {
                    "vendor_id": VENDOR_ID,
                    "status": "active",
                    "stock_mode": "tracked",
                    "stock_qty": 3,
                    "title_override": "Rice",
                },
                {
                    "vendor_id": VENDOR_ID,
                    "status": "active",
                    "stock_mode": "tracked",
                    "stock_qty": 0,
                    "title_override": "Salt",
                },
                {
                    "vendor_id": VENDOR_ID,
                    "status": "active",
                    "stock_mode": "tracked",
                    "stock_qty": 4,
                    "title_override": "Secret",
                },
                {"vendor_id": VENDOR_ID, "status": "draft", "title_override": "Beans"},
                {
                    "vendor_id": VENDOR_ID,
                    "status": "active",
                    "products": {"name": "Sugar", "status": "pending_moderation"},
                },
                {
                    "vendor_id": "other",
                    "status": "active",
                    "stock_mode": "tracked",
                    "stock_qty": 1,
                    "title_override": "Secret",
                },
                {"vendor_id": "other", "status": "draft", "title_override": "Secret"},
            ]
            client = _Client(world)
            assert _inbound(client, text, "m") is enabled
            if not enabled:
                assert not client.inserts
                continue
            body = client.inserts[0]["payload"]["body"]
            assert expected in body and "Secret" not in body
            if number == "4":
                assert "Salt: 0 left" in body
            if number == "5":
                assert "Sugar: waiting for approval" in body
            if number.startswith("3 "):
                assert "Pickup" in body and "ACCEPT 33333333" in body


@pytest.mark.parametrize(
    ("flag", "word", "number", "expected"),
    [
        ("shop", "shop", "9", "Landmark:"),
        ("shop", "hours", "10", "HOURS"),
        ("shop", "landmark", "11", "LANDMARK"),
        ("shop", "logo", "12", "logo"),
        ("stock", "stock", "13", "STOCK"),
        ("add_product", "add", "14", "ADD"),
    ],
)
def test_optional_switches(
    monkeypatch: pytest.MonkeyPatch, flag: str, word: str, number: str, expected: str
) -> None:
    _allow(monkeypatch)
    for enabled in (False, True):
        world = _world(menu=True)
        world["feature_flags"].append({"flag": "wa_vendor_" + flag, "enabled": enabled})
        world["vendor_locations"] = [{"vendor_id": VENDOR_ID, "id": "a", "landmark": "Market"}]
        client = _Client(world)
        assert _inbound(client, "menu", "show")
        assert (f"{number}. {word.upper()}" in client.inserts[-1]["payload"]["body"]) is enabled
        for text in (word.upper() + "!", number):
            handled = _inbound(client, text, text)
            if enabled:
                assert handled and expected in client.inserts[-1]["payload"]["body"]
            elif word == "shop" and text == "SHOP!":
                assert handled and "1. TODAY" in client.inserts[-1]["payload"]["body"]
            else:
                assert not handled


def test_own_orders_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    world = _world(menu=True)
    for code, status in (
        ("aaaa1111", "confirmed"),
        ("bbbb2222", "processing"),
        ("cccc3333", "ready"),
    ):
        world["orders"].append(
            {"vendor_id": VENDOR_ID, "id": code, "status": status, "fulfilment": "delivery"}
        )
    world["orders"].append({"vendor_id": "other", "id": "dddd4444", "status": "ready"})
    client = _Client(world)
    assert _inbound(client, "today", "a")
    body = client.inserts[-1]["payload"]["body"]
    assert "Pack (1) aaaa1111" in body and "Mark ready (1) bbbb2222" in body
    assert "Hand over (1) cccc3333" in body and "dddd" not in body
    assert _inbound(client, "ORDER AAAA1111", "b")
    body = client.inserts[-1]["payload"]["body"]
    assert "Delivery" in body and "PACK aaaa1111" in body
    assert _inbound(client, "order dddd4444", "c")
    assert "does not match" in client.inserts[-1]["payload"]["body"]
    for verb in ("reject", "cancel", "refund", "price"):
        assert not _inbound(client, f"{verb} 33333333", verb)


def test_stop_blocks_shop_menu_confirmation_and_queued_replies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    world = _world(menu=True)
    world["feature_flags"].append({"flag": "wa_vendor_shop", "enabled": True})
    client = _Client(world)
    assert _inbound(client, "6 33333333", "m")
    code = _code(client)
    payload = client.inserts[0]["payload"]
    assert session_allowed(client, payload)
    assert not session_allowed(client, {**payload, "vendor_id": "other"})
    assert not _inbound(client, "STOP!", "stop")
    world["profiles"][0]["whatsapp_stop_at"] = "2026-01-01T00:00:00Z"
    assert not session_allowed(client, payload)
    for text in ("menu", "shop", "9", "today", f"YES {code}"):
        assert not _inbound(client, text, text)
    _process_messages(
        client,
        [
            {
                "from": PHONE,
                "id": "start",
                "timestamp": str(int(time.time())),
                "text": {"body": "START"},
            }
        ],
    )
    assert len(client.inserts) == 1
    assert world["orders"][0]["status"] == "placed"


def test_shop_independent_of_menu_and_sender_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    world = _world(menu=False)
    world["feature_flags"].append({"flag": "wa_vendor_shop", "enabled": True})
    client = _Client(world)
    assert _inbound(client, "  ShOp... ", "one")
    assert "shop pin" in client.inserts[0]["payload"]["body"]
    assert not _inbound(client, "9", "two")
    assert not _inbound(client, "today", "three")
    world["feature_flags"][0]["enabled"] = True
    for word in ("menu", "shop", "today", "low", "drafts", "order 33333333", "6 33333333"):
        monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "+260971000098")
        assert not _inbound(client, word, "blocked")
        _allow(monkeypatch)
        assert not _inbound(client, word, "")
        world["profiles"][0]["notif_prefs"] = {"whatsapp": False}
        assert not _inbound(client, word, "stopped")
        world["profiles"][0]["notif_prefs"] = {"whatsapp": True}
        binding = world["whatsapp_vendor_numbers"].pop()
        assert not _inbound(client, word, "unlinked")
        world["whatsapp_vendor_numbers"].append(binding)
    assert len(client.inserts) == 1


def test_today_and_lookup_include_later_orders(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    world = _world(menu=True)
    world["orders"].extend(
        {"vendor_id": VENDOR_ID, "id": f"{n:08x}", "status": "placed", "fulfilment": "pickup"}
        for n in range(200)
    )
    client = _Client(world)
    assert _inbound(client, "today", "list")
    assert "Accept (201)" in client.inserts[-1]["payload"]["body"]
    assert _inbound(client, "3 33333333", "detail")
    assert "Pickup" in client.inserts[-1]["payload"]["body"]
