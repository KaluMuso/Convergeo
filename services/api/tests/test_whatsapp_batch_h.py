"""Batch H — WhatsApp notification tests only (templates, outbox, webhooks).

No production credentials; fake HMAC-signed webhook bodies only.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.webhooks_whatsapp import verify_hub_signature
from app.services.notifications.dedupe import build_dedupe_key, enqueue_outbox_row
from app.services.notifications.dispatcher import (
    DEFAULT_RECIPIENT_TZ,
    QUIET_HOURS_END,
    QUIET_HOURS_START,
    TemplateClass,
    compute_backoff_seconds,
    get_template_class,
    should_send_now,
)
from app.services.notifications.fallback import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    DEFAULT_CHANNEL_ORDER,
    DeliveryContext,
    FallbackReason,
    resolve_fallback_channel,
)
from app.services.notifications.templates.whatsapp import (
    build_cloud_api_template,
    render_whatsapp_template,
)
from app.supabase_client import SupabaseServiceClient
from fastapi.testclient import TestClient
from tests.batch_h_whatsapp_fixtures import (
    MAX_WHATSAPP_PARAMETER_CHARS,
    iter_event_business_pairs,
    payload_for_event,
    template_for_event,
)
from tests.test_wa_webhook import (
    VERIFY_TOKEN,
    InMemoryStore,
    _inbound_payload,
    _sign_body,
)

WEBHOOK_APP_SECRET = "batch-h-test-secret"


# --- 1) Template rendering: every notification event × business type -----------------


@pytest.mark.parametrize(("business_type", "event"), iter_event_business_pairs())
def test_lifecycle_template_renders_for_business_type(
    business_type: str,
    event: str,
) -> None:
    template = template_for_event(event)
    payload = payload_for_event(business_type=business_type, event=event)  # type: ignore[arg-type]
    rendered = render_whatsapp_template(template, payload)

    assert rendered.template_id == template
    assert rendered.to_e164 == payload["to"]

    for index, value in enumerate(rendered.body_parameters):
        assert isinstance(value, str)
        assert value.strip(), f"empty body parameter {index} for {business_type}:{event}"
        assert len(value) <= MAX_WHATSAPP_PARAMETER_CHARS, (
            f"parameter {index} too long ({len(value)} chars) for {business_type}:{event}"
        )

    for value in rendered.button_parameters:
        assert value.strip()
        assert len(value) <= MAX_WHATSAPP_PARAMETER_CHARS

    api_body = build_cloud_api_template(rendered)
    assert api_body["type"] == "template"
    assert api_body["to"] == payload["to"]


@pytest.mark.parametrize(("business_type", "event"), iter_event_business_pairs())
def test_rendered_cloud_api_payload_fits_meta_variable_limit(
    business_type: str,
    event: str,
) -> None:
    template = template_for_event(event)
    payload = payload_for_event(business_type=business_type, event=event)  # type: ignore[arg-type]
    rendered = render_whatsapp_template(template, payload)
    raw = json.dumps(build_cloud_api_template(rendered), ensure_ascii=False)
    # Meta allows 1024 chars per template variable; total JSON is a sanity guard only.
    for param in rendered.body_parameters + rendered.button_parameters:
        assert 0 < len(param) <= MAX_WHATSAPP_PARAMETER_CHARS
    assert len(raw) < 16_384


# --- 2) Outbox: retry, dedupe reuse, fallback order, marketing quiet hours ----------


class _MinimalOutboxStore:
    def __init__(self) -> None:
        self.outbox: dict[str, dict[str, Any]] = {}

    def table(self, name: str) -> Any:
        assert name == "notification_outbox"
        return self

    def insert(self, row: dict[str, Any]) -> Any:
        self._row = row
        return self

    def execute(self) -> Any:
        dedupe_key = self._row["dedupe_key"]
        if any(r["dedupe_key"] == dedupe_key for r in self.outbox.values()):
            return MagicMock(data=None)
        row_id = str(uuid.uuid4())
        self.outbox[row_id] = copy.deepcopy(self._row)
        return MagicMock(data=[self.outbox[row_id]])


def test_outbox_enqueue_retry_uses_exponential_backoff() -> None:
    assert compute_backoff_seconds(1, base_seconds=60) == 60
    assert compute_backoff_seconds(2, base_seconds=60) == 120
    assert compute_backoff_seconds(3, base_seconds=60) == 240


def test_outbox_idempotency_key_reuse_returns_none_without_second_row() -> None:
    store = _MinimalOutboxStore()
    key = build_dedupe_key("order_confirmed", "ord-batch-h-1", CHANNEL_WHATSAPP)
    first = enqueue_outbox_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-batch-h-1",
        channel=CHANNEL_WHATSAPP,
        template="order_confirmed",
        payload={"recipient_id": "user-1"},
    )
    second = enqueue_outbox_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-batch-h-1",
        channel=CHANNEL_WHATSAPP,
        template="order_confirmed",
        payload={"recipient_id": "user-1"},
    )
    assert first is not None
    assert second is None
    assert first["dedupe_key"] == key
    assert len(store.outbox) == 1


def test_fallback_chain_order_whatsapp_then_email() -> None:
    """SMS is parked (SMS_FALLBACK_ENABLED=False): an SMS pref must not bring it back."""
    prefs = {"whatsapp": True, "sms": True, "email": True}
    assert DEFAULT_CHANNEL_ORDER == (CHANNEL_WHATSAPP, CHANNEL_EMAIL)

    wa_fail = resolve_fallback_channel(
        DeliveryContext(channel=CHANNEL_WHATSAPP, send_failed=True),
        prefs,
    )
    assert wa_fail.next_channel == CHANNEL_EMAIL
    assert wa_fail.reason == FallbackReason.WHATSAPP_FAILED


def test_fallback_without_whatsapp_opt_in_goes_to_email() -> None:
    decision = resolve_fallback_channel(
        DeliveryContext(channel=CHANNEL_WHATSAPP, whatsapp_opt_in=False),
        {"whatsapp": True, "sms": True, "email": True},
    )
    assert decision.next_channel == CHANNEL_EMAIL
    assert decision.reason == FallbackReason.WHATSAPP_NO_OPT_IN


def test_fallback_is_exhausted_when_email_disabled_even_if_sms_preferred() -> None:
    decision = resolve_fallback_channel(
        DeliveryContext(channel=CHANNEL_WHATSAPP, send_failed=True),
        {"whatsapp": True, "sms": True, "email": False},
    )
    assert decision.next_channel is None
    assert decision.reason == FallbackReason.EXHAUSTED


def _lusaka(hour: int, minute: int = 0) -> datetime:
    tz = ZoneInfo(DEFAULT_RECIPIENT_TZ)
    return datetime(2026, 7, 10, hour, minute, tzinfo=tz).astimezone(UTC)


@pytest.mark.parametrize(
    ("hour", "marketing_allowed"),
    [
        (QUIET_HOURS_START - 1, True),
        (QUIET_HOURS_START, False),
        (23, False),
        (QUIET_HOURS_END - 1, False),
        (QUIET_HOURS_END, True),
        (12, True),
    ],
)
def test_marketing_only_respects_quiet_hours(hour: int, marketing_allowed: bool) -> None:
    """Product policy: marketing deferred 21:00–07:00 Africa/Lusaka (utility always sends)."""
    now = _lusaka(hour)
    assert should_send_now(TemplateClass.MARKETING, now, DEFAULT_RECIPIENT_TZ) is marketing_allowed


@pytest.mark.parametrize("hour", [20, 21, 3, 7, 14])
def test_transactional_sends_during_quiet_hours(hour: int) -> None:
    now = _lusaka(hour)
    assert should_send_now(TemplateClass.TRANSACTIONAL, now, DEFAULT_RECIPIENT_TZ) is True


def test_marketing_whatsapp_templates_classified() -> None:
    for template in ("birthday_greeting", "points_earned", "vendor_weekly_digest"):
        assert get_template_class(template) is TemplateClass.MARKETING


def test_dedupe_key_reuse_across_channels_is_distinct_rows() -> None:
    """Same lifecycle event may fan out to email fallback with a different channel suffix."""
    store = _MinimalOutboxStore()
    wa = enqueue_outbox_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-batch-h-2",
        channel=CHANNEL_WHATSAPP,
        template="order_confirmed",
        payload={"recipient_id": "user-2"},
    )
    email = enqueue_outbox_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-batch-h-2",
        channel=CHANNEL_EMAIL,
        template="order_confirmed",
        payload={"recipient_id": "user-2"},
    )
    assert wa is not None and email is not None
    assert wa["dedupe_key"] != email["dedupe_key"]
    assert len(store.outbox) == 2


# --- 3) Webhooks — signed payloads (no real secrets) --------------------------------


@pytest.fixture
def wa_store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture
def wa_client(
    wa_store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("WHATSAPP_APP_SECRET", WEBHOOK_APP_SECRET)

    service_wrapper = MagicMock(spec=SupabaseServiceClient)
    service_wrapper.client = wa_store

    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client

    app.dependency_overrides.clear()


def test_webhook_accepts_valid_hmac_signature() -> None:
    body = b'{"object":"whatsapp_business_account"}'
    header = "sha256=" + hmac.new(WEBHOOK_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    assert verify_hub_signature(
        raw_body=body, signature_header=header, app_secret=WEBHOOK_APP_SECRET
    )


@pytest.mark.parametrize(
    "signature_header",
    [None, "", "sha256=not-the-digest", "sha1=deadbeef"],
)
def test_webhook_rejects_bad_or_missing_signature(signature_header: str | None) -> None:
    body = b'{"ping":1}'
    assert not verify_hub_signature(
        raw_body=body,
        signature_header=signature_header,
        app_secret=WEBHOOK_APP_SECRET,
    )


def test_webhook_post_valid_signature_accepted(
    wa_client: TestClient,
    wa_store: InMemoryStore,
) -> None:
    wa_store.seed_profile()
    body = json.dumps(_inbound_payload(body="STOP", message_id="wamid.batch-h-valid")).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body, secret=WEBHOOK_APP_SECRET),
    }
    response = wa_client.post("/webhooks/whatsapp", content=body, headers=headers)
    assert response.status_code == 200
    assert wa_store.profile_updates >= 1


def test_webhook_post_bad_signature_rejected(
    wa_client: TestClient,
    wa_store: InMemoryStore,
) -> None:
    wa_store.seed_profile()
    body = json.dumps(_inbound_payload(body="STOP")).encode()
    response = wa_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert response.status_code == 403
    assert wa_store.profile_updates == 0


def test_webhook_post_missing_signature_rejected(
    wa_client: TestClient,
    wa_store: InMemoryStore,
) -> None:
    wa_store.seed_profile()
    body = json.dumps(_inbound_payload(body="STOP")).encode()
    response = wa_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 403
    assert wa_store.profile_updates == 0


def test_webhook_duplicate_inbound_message_ignored(
    wa_client: TestClient,
    wa_store: InMemoryStore,
) -> None:
    wa_store.seed_profile()
    inbound_id = "wamid.batch-h-dup"
    body = json.dumps(_inbound_payload(body="STOP", message_id=inbound_id)).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body, secret=WEBHOOK_APP_SECRET),
    }
    assert wa_client.post("/webhooks/whatsapp", content=body, headers=headers).status_code == 200
    assert wa_client.post("/webhooks/whatsapp", content=body, headers=headers).status_code == 200
    acks = [
        row for row in wa_store.outbox.values() if row.get("template") == "compliance_confirmation"
    ]
    assert len(acks) == 1
    assert wa_store.outbox_inserts == 1
