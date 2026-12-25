"""Inbound WhatsApp: store once, auto-reply only to a verified phone, else admin inbox."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.services.whatsapp_inbound import classify_intent, handle_inbound_message

PROFILE = {"id": "11111111-2222-3333-4444-555555555555", "phone": "+260971000001", "locale": "en"}
ORDER_ID = "abcdef12-0000-0000-0000-000000000000"
MESSAGES = {
    "en": {
        "inbound": {
            "orderStatus": {"shipped": "Order {ref} is out for delivery."},
            "noOrders": "We could not find a recent order for this number.",
        }
    }
}


class _Result:
    def __init__(self, data: Any) -> None:
        self.data = data


class _Query:
    def __init__(self, db: _FakeDb, table: str) -> None:
        self.db, self.table_name = db, table
        self.op = "select"
        self.payload: Any = None

    def select(self, *_a: Any) -> _Query:
        return self

    def eq(self, *_a: Any) -> _Query:
        return self

    def order(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def limit(self, *_a: Any) -> _Query:
        return self

    def maybe_single(self) -> _Query:
        return self

    def upsert(self, payload: dict[str, Any], **_k: Any) -> _Query:
        self.op, self.payload = "upsert", payload
        return self

    def update(self, payload: dict[str, Any]) -> _Query:
        self.op, self.payload = "update", payload
        return self

    def execute(self) -> _Result:
        db = self.db
        if self.table_name == "feature_flags":
            return _Result({"enabled": db.flag_on} if db.flag_on is not None else None)
        if self.table_name == "orders":
            return _Result(db.orders)
        if self.table_name == "profiles":
            return _Result(db.profile_row)
        if self.op == "upsert":
            key = self.payload["wa_message_id"]
            if key in db.rows:
                return _Result([])
            db.rows[key] = dict(self.payload)
            return _Result([self.payload])
        if self.op == "update":
            for row in db.rows.values():
                row.update(self.payload)
            return _Result([])
        return _Result(None)


class _FakeDb:
    def __init__(
        self,
        *,
        flag_on: bool | None = True,
        confirmed: bool = True,
        auth_phone: str = "260971000001",
    ) -> None:
        self.flag_on = flag_on
        self.rows: dict[str, dict[str, Any]] = {}
        self.orders: list[dict[str, Any]] = [{"id": ORDER_ID, "status": "shipped"}]
        self.profile_row: dict[str, Any] | None = {
            "whatsapp_stop_at": None,
            "whatsapp_opt_in_at": None,
        }
        confirmed_at = "2026-01-01T00:00:00Z" if confirmed else None
        self.auth = SimpleNamespace(
            admin=SimpleNamespace(
                get_user_by_id=lambda _i: SimpleNamespace(
                    user=SimpleNamespace(phone_confirmed_at=confirmed_at, phone=auth_phone)
                )
            )
        )

    def table(self, name: str) -> _Query:
        return _Query(self, name)


def _item(text: str, msg_id: str = "wamid.1") -> dict[str, Any]:
    return {"id": msg_id, "from": "260971000001", "type": "text", "text": {"body": text}}


def _run(
    db: _FakeDb,
    text: str,
    sent: list[tuple[str, str]],
    msg_id: str = "wamid.1",
    *,
    auto_reply: bool = True,
) -> str:
    def send(to: str, body: str) -> bool:
        sent.append((to, body))
        return True

    return handle_inbound_message(
        db,
        sender="260971000001",
        item=_item(text, msg_id),
        profile=PROFILE,
        load_messages=lambda loc: MESSAGES.get(loc, {}),
        send=send,
        auto_reply=auto_reply,
    )


def test_intent_classification() -> None:
    assert classify_intent("Where is my order?") == "order_status"
    assert classify_intent("hi, order status please") == "order_status"
    assert classify_intent("ord-ab12cd34") == "order_status"
    assert classify_intent("I want a refund") == "other"
    # Mentioning an order is not a status request: these must stay open for a person.
    assert classify_intent("Please cancel my order") == "other"
    assert classify_intent("I need a refund for my order") == "other"
    assert classify_intent("My order arrived damaged") == "other"
    assert classify_intent("where is my order, I want to cancel") == "other"
    assert classify_intent("my order") == "other"
    assert classify_intent(None) == "other"


def test_flag_off_or_missing_stores_nothing_and_never_replies() -> None:
    for flag in (False, None):
        db = _FakeDb(flag_on=flag)
        sent: list[tuple[str, str]] = []
        assert _run(db, "where is my order", sent) == "disabled"
        assert db.rows == {} and sent == []


def test_verified_phone_gets_order_status_once() -> None:
    db = _FakeDb()
    sent: list[tuple[str, str]] = []
    assert _run(db, "Where is my order?", sent) == "auto_replied"
    assert sent == [("260971000001", "Order ABCDEF12 is out for delivery.")]
    assert db.rows["wamid.1"]["status"] == "auto_replied"
    # Meta retry of the same message: stored once, no second reply.
    assert _run(db, "Where is my order?", sent) == "duplicate"
    assert len(sent) == 1


def test_without_auto_reply_the_message_is_only_kept_for_a_person() -> None:
    db = _FakeDb()
    sent: list[tuple[str, str]] = []
    assert _run(db, "where is my order", sent, auto_reply=False) == "stored"
    assert sent == [] and db.rows["wamid.1"]["status"] == "open"


def test_explicit_order_reference_is_left_for_a_person() -> None:
    db = _FakeDb()
    sent: list[tuple[str, str]] = []
    assert _run(db, "status of ord-12345678 please", sent) == "stored"
    assert sent == []
    assert db.rows["wamid.1"]["status"] == "open"


def test_unverified_phone_never_gets_order_status_and_goes_to_inbox() -> None:
    db = _FakeDb(confirmed=False)
    sent: list[tuple[str, str]] = []
    assert _run(db, "where is my order", sent) == "stored"
    assert sent == []
    assert db.rows["wamid.1"]["status"] == "open"


def test_other_messages_route_to_admin_inbox_without_reply() -> None:
    db = _FakeDb()
    sent: list[tuple[str, str]] = []
    assert _run(db, "my vendor is rude", sent) == "stored"
    assert sent == []
    assert db.rows["wamid.1"]["status"] == "open"
    assert db.rows["wamid.1"]["intent"] == "other"


def test_blocked_reply_leaves_message_open_for_admin() -> None:
    db = _FakeDb()
    result = handle_inbound_message(
        db,
        sender="260971000001",
        item=_item("where is my order"),
        profile=PROFILE,
        load_messages=lambda loc: MESSAGES.get(loc, {}),
        send=lambda _to, _body: False,
    )
    assert result == "stored"
    assert db.rows["wamid.1"]["status"] == "open"


def test_unknown_sender_is_stored_but_never_answered() -> None:
    db = _FakeDb()
    sent: list[tuple[str, str]] = []

    def _send(to: str, body: str) -> bool:
        sent.append((to, body))
        return True

    result = handle_inbound_message(
        db,
        sender="260971009999",
        item=_item("where is my order"),
        profile=None,
        load_messages=lambda loc: MESSAGES.get(loc, {}),
        send=_send,
    )
    assert result == "stored" and sent == []


def test_no_orders_reply_and_long_body_is_truncated() -> None:
    db = _FakeDb()
    sent: list[tuple[str, str]] = []
    db.orders = []
    # The reply promises a person will follow up, so the row stays open for the human queue.
    assert _run(db, "where is my order " + "x" * 5000, sent) == "stored"
    assert sent[0][1].startswith("We could not find")
    assert db.rows["wamid.1"]["status"] == "open"
    assert len(db.rows["wamid.1"]["body"]) == 2000


def test_sender_must_equal_the_confirmed_auth_phone() -> None:
    # The profile phone matches the sender, but the user's CONFIRMED auth phone is a
    # different number: never reveal order status.
    db = _FakeDb(auth_phone="260971555555")
    sent: list[tuple[str, str]] = []
    assert _run(db, "where is my order", sent) == "stored"
    assert sent == []
    assert db.rows["wamid.1"]["status"] == "open"


def test_plus_prefix_and_spacing_do_not_break_the_phone_match() -> None:
    db = _FakeDb(auth_phone="+260 971 000 001")
    sent: list[tuple[str, str]] = []
    assert _run(db, "where is my order", sent) == "auto_replied"


class _ProfilesClient:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def table(self, _name: str) -> _ProfilesClient:
        return self

    def select(self, *_a: Any) -> _ProfilesClient:
        return self

    def eq(self, *_a: Any) -> _ProfilesClient:
        return self

    def limit(self, *_a: Any) -> _ProfilesClient:
        return self

    def execute(self) -> _Result:
        return _Result(self.rows)


def test_duplicate_profiles_phone_is_ambiguous_and_never_answered() -> None:
    from app.routers.webhooks_whatsapp import _resolve_unique_profile_by_phone

    one = {"id": "p1", "phone": "+260971000001", "locale": "en"}
    two = {"id": "p2", "phone": "+260971000001", "locale": "en"}
    assert _resolve_unique_profile_by_phone(_ProfilesClient([one, two]), "260971000001") is None
    assert _resolve_unique_profile_by_phone(_ProfilesClient([]), "260971000001") is None
    assert _resolve_unique_profile_by_phone(_ProfilesClient([one]), "260971000001") == one


def test_no_automatic_reply_after_stop_but_the_message_is_kept() -> None:
    db = _FakeDb()
    db.profile_row = {"whatsapp_stop_at": "2026-12-20T10:00:00+00:00", "whatsapp_opt_in_at": None}
    sent: list[tuple[str, str]] = []
    assert _run(db, "Where is my order?", sent) == "stored"
    assert sent == []
    assert db.rows["wamid.1"]["status"] == "open"


def test_a_later_start_lifts_the_stop_and_replies_resume() -> None:
    db = _FakeDb()
    db.profile_row = {
        "whatsapp_stop_at": "2026-12-20T10:00:00+00:00",
        "whatsapp_opt_in_at": "2026-12-21T10:00:00+00:00",
    }
    sent: list[tuple[str, str]] = []
    assert _run(db, "Where is my order?", sent) == "auto_replied"
    assert len(sent) == 1


def test_unreadable_stop_state_means_no_automatic_reply() -> None:
    db = _FakeDb()
    db.profile_row = None
    sent: list[tuple[str, str]] = []
    assert _run(db, "Where is my order?", sent) == "stored"
    assert sent == []
