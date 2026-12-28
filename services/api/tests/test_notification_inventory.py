"""Email + in-app coverage for every transactional notification (SMS/WhatsApp off).

Guards: no template can be enqueued without an inventory entry, every transactional entry
has branded Convergeo email copy and an in-app row, a missing/unknown template is never sent
as a receipt, and a pickup PIN never reaches an email.
"""

from __future__ import annotations

import copy
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from app.services.notifications.adapters.base import (
    ChannelAdapter,
    FailureKind,
    NoopAdapter,
    OutboxMessage,
)
from app.services.notifications.adapters.email import (
    EMAIL_TEMPLATES,
    TEMPLATE_STREAMS,
    ResendEmailAdapter,
    UnknownEmailTemplateError,
    render_email_html,
)
from app.services.notifications.dispatcher import (
    NotificationDispatcher,
    live_channels_from_env,
    route_to_live_channel,
)
from app.services.notifications.events import EVENT_REGISTRY
from app.services.notifications.inventory import (
    BY_TEMPLATE,
    EMAIL_REQUIRED,
    INVENTORY,
    in_app_spec,
    recipient_user_id,
    write_in_app,
)
from app.services.notifications.templates.whatsapp import WHATSAPP_TEMPLATES as WA_TEMPLATES

APP = Path(__file__).resolve().parents[1] / "app"
MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"

# Sample payload rich enough for every placeholder.
SAMPLE: dict[str, Any] = {
    "order_id": "0f8fad5b-d9cb-469f-a165-70867728950e",
    "order_reference": "0F8FAD5B",
    "amount_ngwee": 12_500,
    "total_ngwee": 12_500,
    "to_status": "ready",
    "reason": "Photo too dark",
    "note": "Please fix the title",
    "category": "Plumbing",
    "event_title": "Lusaka Jazz Night",
    "event_date": "12 Dec 2026",
    "venue": "Mulungushi",
    "stock_qty": 2,
    "title": "Blue kettle",
    "payout_msisdn": "0761359005",
    "payout_hold_until": "2026-12-09T10:00:00+00:00",
    "pickup_pin": "424242",
    "pickup_details": "PIN 424242",
}

PHRASES_BANNED = ("momo", "whatsapp", "424242", "{", "}")


def _all_template_literals() -> set[str]:
    """Every template name the API source enqueues (literals + *_TEMPLATE constants)."""
    found: set[str] = set()
    pattern = re.compile(
        r"(?:template\s*=\s*|\b[A-Z][A-Z0-9_]*TEMPLATE[A-Z0-9_]*\s*=\s*)\"([a-z0-9_-]+)\""
    )
    for path in APP.rglob("*.py"):
        if "templates" in path.parts or path.name in {"inventory.py"}:
            continue
        found.update(pattern.findall(path.read_text()))
    return found


def test_inventory_has_unique_templates() -> None:
    names = [e.template for e in INVENTORY]
    assert len(names) == len(set(names))


def test_every_enqueued_template_is_in_the_inventory() -> None:
    known = set(BY_TEMPLATE)
    missing = (
        (
            _all_template_literals()
            | set(WA_TEMPLATES)
            | {m.template for m in EVENT_REGISTRY.values() if m is not None}
        )
        - known
        - {"payment_receipt", "order_receipt"}
    )
    # Generic helper arguments ("template=template") are not literals; anything here is real.
    assert not missing, f"enqueued without an inventory entry: {sorted(missing)}"


@pytest.mark.parametrize("template", sorted(EMAIL_REQUIRED))
def test_transactional_template_has_email_and_stream(template: str) -> None:
    entry = BY_TEMPLATE[template]
    if entry.audience == "ops" or entry.kind != "transactional":
        pytest.skip("not a person-facing transactional")
    assert template in EMAIL_TEMPLATES, f"{template} has no email copy"
    assert template in TEMPLATE_STREAMS


@pytest.mark.parametrize("template", sorted(EMAIL_TEMPLATES))
def test_email_copy_is_branded_and_clean(template: str) -> None:
    subject, body, subject_key, body_key = render_email_html(template, payload=dict(SAMPLE))
    text = f"{subject} {body}".lower()
    assert subject.startswith("[Convergeo ")
    assert "vergeo5" in body.lower()
    for banned in PHRASES_BANNED:
        if banned in ("{", "}"):
            assert banned not in subject + body
        else:
            assert banned not in text, f"{template} contains {banned!r}"
    if template not in {"payment_receipt", "order_receipt"}:
        assert "receipt" not in text or template in {"payment_received"}, template
    assert subject_key.startswith("notifications.email.")
    assert body_key.startswith("notifications.email.")


def test_delivery_ready_email_waits_for_a_rider() -> None:
    _, waiting, _, _ = render_email_html(
        "order_status_changed",
        payload={**SAMPLE, "order_id": "ORD-1", "to_status": "ready", "fulfilment": "delivery"},
    )
    assert "waiting for a rider to collect it" in waiting
    assert "on its way" not in waiting.lower()
    assert "ready for pickup" not in waiting.lower()

    _, pickup, _, _ = render_email_html(
        "order_status_changed",
        payload={**SAMPLE, "order_id": "ORD-1", "to_status": "ready", "fulfilment": "pickup"},
    )
    assert "ready for pickup" in pickup.lower()

    _, shipped, _, _ = render_email_html(
        "order_status_changed",
        payload={**SAMPLE, "order_id": "ORD-1", "to_status": "shipped", "fulfilment": "delivery"},
    )
    assert "on its way" in shipped.lower()


def test_ready_pickup_email_never_contains_the_pin() -> None:
    _, body, _, _ = render_email_html("order_ready_pickup", payload=dict(SAMPLE))
    assert "424242" not in body
    assert "My orders" in body


def test_unknown_template_is_not_rendered_as_receipt() -> None:
    with pytest.raises(UnknownEmailTemplateError):
        render_email_html("rfq_job_expired_typo", payload=SAMPLE)


@pytest.mark.asyncio
@pytest.mark.parametrize("template", [None, "", "no_such_template"])
async def test_adapter_refuses_missing_or_unknown_template(template: str | None) -> None:
    adapter = ResendEmailAdapter(api_key="k")
    result = await adapter.send(
        OutboxMessage(
            id="1",
            dedupe_key="x:1:email",
            channel="email",
            template=template,
            payload={"email": "a@example.com"},
        )
    )
    assert result.success is False
    assert result.failure_kind is FailureKind.PERMANENT


@pytest.mark.parametrize(
    "entry",
    [e for e in INVENTORY if e.kind == "transactional" and e.audience != "ops"],
    ids=lambda e: e.template,
)
def test_every_person_facing_transactional_has_in_app(entry: Any) -> None:
    assert entry.in_app in {"db_trigger", "table_trigger", "python", "n/a"}
    if entry.template == "import_quote_ready":
        return  # written by the admin quote endpoint itself
    if entry.template == "order_delivered_report":
        return  # the bell for a delivery comes from the ``order_delivered`` row
    assert entry.in_app != "n/a", f"{entry.template} would be email-only"
    if entry.in_app == "python":
        spec = in_app_spec(entry.template, {**SAMPLE, "customer_id": "c1"}, "u1")
        assert spec is not None
        assert re.fullmatch(
            r"notifications\.inApp\.(customer|vendor)\.[a-z][a-z0-9_]{1,62}", spec["i18n_key"]
        )
        assert spec["audience"] in ("customer", "vendor")
        assert "424242" not in str(spec)
        assert spec["link_path"] is None or re.fullmatch(
            r"/[A-Za-z0-9/_-]{0,200}", spec["link_path"]
        )


def test_db_trigger_claims_match_the_sql() -> None:
    sql = "\n".join(
        p.read_text()
        for p in MIGRATIONS.glob("*.sql")
        if "in_app_from_outbox" in p.read_text() or "enqueue_in_app_notification" in p.read_text()
    )
    for entry in INVENTORY:
        if entry.kind == "transactional" and entry.in_app in {"db_trigger", "table_trigger"}:
            assert f"'{entry.template}'" in sql or entry.template in sql, entry.template


def test_in_app_i18n_keys_exist_in_all_locales() -> None:
    import json

    root = Path(__file__).resolve().parents[3] / "packages" / "i18n" / "messages"
    for locale in ("en", "bem", "nya", "fr", "zh"):
        inapp = json.loads((root / locale / "notifications.json").read_text())["inApp"]
        for entry in INVENTORY:
            if entry.in_app != "python":
                continue
            spec = in_app_spec(entry.template, {"customer_id": "c1"}, "u1")
            assert spec is not None
            assert spec["type"] in inapp[spec["audience"]], (locale, entry.template)
    en = json.loads((root / "en" / "notifications.json").read_text())["inApp"]
    # rfq_reply can be shown to either side.
    assert "rfq_reply" in en["customer"] and "rfq_reply" in en["vendor"]


# --- Dispatcher: WhatsApp/SMS off -> email + in-app ---------------------------------------


class _Table:
    def __init__(self, rows: list[dict[str, Any]], unique: tuple[str, ...] = ()) -> None:
        self.rows = rows
        self.unique = unique
        self._filters: list[tuple[str, Any]] = []
        self._any_of: list[tuple[str, list[Any]]] = []
        self._op = "select"
        self._payload: Any = None
        self._single = False

    def select(self, *_a: Any) -> _Table:
        self._op = "select"
        return self

    def eq(self, col: str, val: Any) -> _Table:
        self._filters.append((col, val))
        return self

    def in_(self, col: str, values: list[Any]) -> _Table:
        self._any_of.append((col, list(values)))
        return self

    def or_(self, *_a: Any) -> _Table:
        return self

    def order(self, *_a: Any) -> _Table:
        return self

    def limit(self, *_a: Any) -> _Table:
        return self

    def maybe_single(self) -> _Table:
        self._single = True
        return self

    def insert(self, payload: dict[str, Any]) -> _Table:
        self._op, self._payload = "insert", payload
        return self

    def update(self, payload: dict[str, Any]) -> _Table:
        self._op, self._payload = "update", payload
        return self

    def execute(self) -> SimpleNamespace:
        match = [
            r
            for r in self.rows
            if all(r.get(c) == v for c, v in self._filters)
            and all(r.get(c) in values for c, values in self._any_of)
        ]
        if self._op == "insert":
            key = [self._payload.get(c) for c in self.unique]
            if self.unique and any([r.get(c) for c in self.unique] == key for r in self.rows):
                err = Exception("duplicate")
                err.code = "23505"  # type: ignore[attr-defined]
                raise err
            self.rows.append(copy.deepcopy(self._payload))
            self.rows[-1].setdefault("updated_at", "v0")  # mirrors the real column default
            return SimpleNamespace(data=[self._payload])
        if self._op == "update":
            for row in match:
                row.update(copy.deepcopy(self._payload))
                row["updated_at"] = f"v{int(str(row.get('updated_at', 'v0'))[1:]) + 1}"  # trigger
            return SimpleNamespace(data=[copy.deepcopy(r) for r in match])
        data = [copy.deepcopy(r) for r in match]
        return SimpleNamespace(data=(data[0] if data else None) if self._single else data)


class _Client:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "notification_outbox": [],
            "profiles": [
                {"id": "cust-1", "phone": "+260970000001", "locale": "en", "notif_prefs": {}}
            ],
            "vendors": [{"id": "ven-1", "owner_user_id": "owner-1"}],
            "in_app_notifications": [],
            "orders": [],
            "audit_log": [],
        }
        self.auth = SimpleNamespace(
            admin=SimpleNamespace(
                get_user_by_id=lambda uid: SimpleNamespace(
                    user=SimpleNamespace(email=f"{uid}@example.com")
                )
            )
        )

    def table(self, name: str) -> _Table:
        unique = (
            ("recipient_user_id", "audience", "dedupe_key")
            if name == "in_app_notifications"
            else ()
        )
        return _Table(self.tables[name], unique)

    @property
    def client(self) -> _Client:
        return self


def _enqueue(
    client: _Client, template: str, payload: dict[str, Any], channel: str = "whatsapp"
) -> None:
    client.tables["notification_outbox"].append(
        {
            "id": str(uuid.uuid4()),
            "dedupe_key": f"{template}:{payload.get('order_id', 'e1')}:{channel}",
            "channel": channel,
            "template": template,
            "payload": payload,
            "status": "pending",
            "attempts": 0,
            "next_retry_at": None,
            "updated_at": "v0",
        }
    )


class _Recorder(NoopAdapter):
    pass


def _dispatcher(
    client: _Client, live: frozenset[str] | None
) -> tuple[NotificationDispatcher, dict[str, _Recorder]]:
    recorders = {c: _Recorder() for c in ("whatsapp", "sms", "email")}
    adapters: dict[str, ChannelAdapter] = dict(recorders)
    return (
        NotificationDispatcher(
            client,
            adapters,
            channel_pace_seconds={},
            live_channels=live,
        ),
        recorders,
    )


def test_route_to_live_channel() -> None:
    assert route_to_live_channel("whatsapp", frozenset({"email"})) == "email"
    assert route_to_live_channel("sms", frozenset({"email"})) == "email"
    assert route_to_live_channel("whatsapp", frozenset({"sms", "email"})) == "sms"
    assert route_to_live_channel("whatsapp", None) == "whatsapp"
    assert route_to_live_channel("email", frozenset({"email"})) == "email"


def test_route_only_moves_forward_when_whatsapp_live_and_sms_off() -> None:
    live = frozenset({"whatsapp", "email"})
    assert route_to_live_channel("whatsapp", live) == "whatsapp"
    # A failed WhatsApp send queues an sms fallback row: it must go to email, not back.
    assert route_to_live_channel("sms", live) == "email"
    assert route_to_live_channel("email", live) == "email"


@pytest.mark.asyncio
async def test_sms_fallback_row_goes_to_email_when_whatsapp_live_sms_off() -> None:
    client = _Client()
    _enqueue(client, "order_refund_required", {"order_id": "o1", "customer_id": "cust-1"}, "sms")
    dispatcher, adapters = _dispatcher(client, frozenset({"whatsapp", "email"}))
    await dispatcher.run_batch()
    assert not adapters["whatsapp"].sent and not adapters["sms"].sent
    assert len(adapters["email"].sent) == 1


def test_live_channels_follow_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "WHATSAPP_TOKEN",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "AT_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    assert live_channels_from_env() == frozenset({"email"})
    for name, value in (("AT_API_KEY", "k"), ("AT_USERNAME", "u"), ("AT_SENDER_ID", "s")):
        monkeypatch.setenv(name, value)
    # SMS is parked (21 Dec 2026): Africa's Talking credentials alone never make it live.
    assert live_channels_from_env() == frozenset({"email"})


@pytest.mark.asyncio
async def test_whatsapp_row_goes_straight_to_email_and_writes_in_app() -> None:
    client = _Client()
    _enqueue(
        client,
        "order_refund_required",
        {
            "order_id": "0f8fad5b-d9cb-469f-a165-70867728950e",
            "customer_id": "cust-1",
            "reason": "x",
        },
    )
    dispatcher, adapters = _dispatcher(client, frozenset({"email"}))
    stats = await dispatcher.run_batch()
    assert stats.sent == 1
    assert not adapters["whatsapp"].sent and not adapters["sms"].sent
    [sent] = adapters["email"].sent
    assert sent.payload["email"] == "cust-1@example.com"
    [bell] = client.tables["in_app_notifications"]
    assert bell["audience"] == "customer" and bell["type"] == "order_refund_required"
    assert bell["recipient_user_id"] == "cust-1"


@pytest.mark.asyncio
async def test_vendor_only_payload_resolves_owner_for_email_and_in_app() -> None:
    client = _Client()
    _enqueue(
        client, "enquiry_opened", {"thread_id": "t1", "vendor_id": "ven-1", "customer_id": "cust-1"}
    )
    dispatcher, adapters = _dispatcher(client, frozenset({"email"}))
    await dispatcher.run_batch()
    [sent] = adapters["email"].sent
    assert sent.payload["email"] == "owner-1@example.com"
    [bell] = client.tables["in_app_notifications"]
    assert bell["audience"] == "vendor" and bell["recipient_user_id"] == "owner-1"


@pytest.mark.asyncio
async def test_in_app_is_not_duplicated_on_channel_fallback_rows() -> None:
    client = _Client()
    payload = {"order_id": "o1", "customer_id": "cust-1"}
    _enqueue(client, "order_refund_required", payload, channel="whatsapp")
    _enqueue(client, "order_refund_required", payload, channel="email")
    dispatcher, _ = _dispatcher(client, frozenset({"email"}))
    await dispatcher.run_batch()
    assert len(client.tables["in_app_notifications"]) == 1


@pytest.mark.asyncio
async def test_pickup_pin_never_in_email_but_stale_ref_still_suppressed() -> None:
    from app.services.pickup.tokens import derive_pin, hash_pin

    client = _Client()
    order_id = "0f8fad5b-d9cb-469f-a165-70867728950e"
    pin = derive_pin(order_id=order_id, version=1)
    client.tables["orders"].append(
        {
            "id": order_id,
            "status": "ready",
            "pickup_token_version": 1,
            "pickup_pin_hash": hash_pin(pin=pin, order_id=order_id),
        }
    )
    _enqueue(
        client,
        "order_ready_pickup",
        {
            "order_id": order_id,
            "recipient_id": "cust-1",
            "pickup_pin_ref": {"order_id": order_id, "version": 1},
        },
    )
    dispatcher, adapters = _dispatcher(client, frozenset({"email"}))
    await dispatcher.run_batch()
    [sent] = adapters["email"].sent
    assert "pickup_pin" not in sent.payload
    assert pin not in str(sent.payload)
    subject, body, _, _ = render_email_html("order_ready_pickup", payload=sent.payload)
    assert pin not in subject + body


def test_recipient_resolution_order() -> None:
    client = _Client()
    assert (
        recipient_user_id(client, "payout_sent", {"recipient_id": "a", "owner_user_id": "b"}) == "a"
    )
    payload = {"user_id": "cust-1", "vendor_id": "ven-1"}
    assert recipient_user_id(client, "enquiry_opened", payload) == "owner-1"
    assert recipient_user_id(client, "payout_failure_alert", {"recipient_id": "founder"}) is None
    assert recipient_user_id(client, "order_status_changed", {"customer_id": "cust-1"}) == "cust-1"
    assert recipient_user_id(client, "enquiry_opened", {"vendor_id": "ven-1"}) == "owner-1"


def test_write_in_app_ignores_trigger_covered_templates() -> None:
    client = _Client()
    assert (
        write_in_app(
            client,
            template="order_confirmed",
            dedupe_key="order_confirmed:o1:email",
            payload={"recipient_id": "u"},
        )
        is False
    )
    assert client.tables["in_app_notifications"] == []


def test_not_accepted_bell_names_the_product_and_the_reason() -> None:
    spec = in_app_spec(
        "product_not_accepted",
        {"vendor_id": "ven-1", "title": "Blue kettle", "note": "Duplicate of an existing product"},
        "owner-1",
    )
    assert spec is not None
    assert spec["params"]["title"] == "Blue kettle"
    assert spec["params"]["note"] == "Duplicate of an existing product"


def test_not_accepted_bell_stays_under_the_params_size_limit_and_never_lacks_a_title() -> None:
    long_cn = "原" * 500
    spec = in_app_spec(
        "product_not_accepted", {"vendor_id": "v", "title": long_cn, "note": long_cn}, "owner-1"
    )
    assert spec is not None
    assert len(json.dumps(spec["params"], ensure_ascii=False).encode()) < 1024
    blank = in_app_spec("product_not_accepted", {"vendor_id": "v", "title": ""}, "owner-1")
    assert blank is not None
    assert blank["params"]["title"]
