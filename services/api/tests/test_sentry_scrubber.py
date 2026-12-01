"""PII-scrubber invariant tests for app.core.sentry.

Asserts that phone / address / email / token are masked in BOTH the event body and
breadcrumbs, and that init_sentry no-ops without a DSN (dev/CI safe)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import app.core.sentry as sentry_module
import pytest
from app.core.sentry import (
    EMAIL_MASK,
    PHONE_MASK,
    REDACTED,
    TOKEN_MASK,
    before_breadcrumb,
    before_send,
    before_send_transaction,
    init_sentry,
    scrub,
)
from app.settings import Settings

PHONE = "+260977123456"
LOCAL_PHONE = "0977123456"
EMAIL = "buyer@example.com"
ADDRESS = "Plot 12, Great East Road, near Manda Hill, Lusaka"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc-123_XYZ"
BEARER = "Bearer sk_live_supersecrettoken0099"


def _blob(value: object) -> str:
    return json.dumps(value)


def _sent(event: dict[str, Any]) -> dict[str, Any]:
    result = before_send(event)
    assert result is not None
    return result


def _crumb(crumb: dict[str, Any]) -> dict[str, Any]:
    result = before_breadcrumb(crumb)
    assert result is not None
    return result


def test_sensitive_keys_redacted_in_event() -> None:
    event = {
        "request": {
            "data": {
                "phone": PHONE,
                "delivery_address": ADDRESS,
                "user_email": EMAIL,
                "access_token": BEARER,
                "refresh_token": "rt_secret",
                "cookie": "session=abc",
                "service_role_key": "srk_live",
                "x-lenco-signature": "deadbeef",
                "webhook_signature": "sig",
                "payment_payload": {"amount": 100},
                "card_number": "4622943127013705",
                "quantity": 3,
            }
        },
        "user": {"id": "user-1", "email": EMAIL, "phone_number": PHONE},
    }
    scrubbed = _sent(event)
    data = scrubbed["request"]["data"]
    assert data["phone"] == REDACTED
    assert data["delivery_address"] == REDACTED
    assert data["user_email"] == REDACTED
    assert data["access_token"] == REDACTED
    assert data["refresh_token"] == REDACTED
    assert data["cookie"] == REDACTED
    assert data["service_role_key"] == REDACTED
    assert data["x-lenco-signature"] == REDACTED
    assert data["webhook_signature"] == REDACTED
    assert data["payment_payload"] == REDACTED
    assert data["card_number"] == REDACTED
    # Non-PII field untouched.
    assert data["quantity"] == 3
    assert scrubbed["user"]["id"] == "user-1"
    assert scrubbed["user"]["email"] == REDACTED
    assert scrubbed["user"]["phone_number"] == REDACTED
    # None of the raw PII survives anywhere in the serialised event.
    blob = _blob(scrubbed)
    for pii in (PHONE, EMAIL, ADDRESS, "supersecrettoken", "srk_live", "deadbeef"):
        assert pii not in blob


def test_free_text_patterns_masked_in_event_message() -> None:
    event = {
        "message": (f"login failed for {EMAIL} from {PHONE} using {BEARER} and jwt {JWT}"),
        "logentry": {"message": f"local number {LOCAL_PHONE} bounced"},
    }
    scrubbed = _sent(event)
    msg = scrubbed["message"]
    assert EMAIL not in msg and EMAIL_MASK in msg
    assert PHONE not in msg and PHONE_MASK in msg
    assert "supersecrettoken" not in msg and TOKEN_MASK in msg
    assert JWT not in msg and TOKEN_MASK in msg
    assert LOCAL_PHONE not in scrubbed["logentry"]["message"]
    assert PHONE_MASK in scrubbed["logentry"]["message"]


_FIXTURES = json.loads(
    (
        Path(__file__).resolve().parents[3]
        / "packages"
        / "observability"
        / "src"
        / "phone-fixtures.json"
    ).read_text(encoding="utf-8")
)


@pytest.mark.parametrize("number", _FIXTURES["positives"])
def test_phone_fixture_positives_masked(number: str) -> None:
    scrubbed = before_send({"message": f"call {number} now"})
    assert scrubbed is not None
    assert scrubbed["message"] == f"call {PHONE_MASK} now", number


@pytest.mark.parametrize("text", _FIXTURES["negatives"])
def test_phone_fixture_negatives_untouched(text: str) -> None:
    scrubbed = before_send({"message": text})
    assert scrubbed is not None
    assert scrubbed["message"] == text


def test_formatted_numbers_masked_in_every_event_part() -> None:
    number = "+260 977 123 456"
    local = "0977-123-456"
    event = {
        "message": f"a {number}",
        "logentry": {"message": f"b {local}", "params": [f"c {number}"]},
        "exception": {"values": [{"type": "ValueError", "value": f"bad {number}"}]},
        "extra": {"note": f"call {local}"},
        "contexts": {"job": {"detail": f"to {number}"}},
        "tags": {"hint": f"{local}"},
        "request": {
            "url": f"https://api.example.invalid/x?to=%2B260%20977%20123%20456&n={local}",
            "query_string": "to=+260+977+123+456",
            "data": {"free_text": f"ring {local}"},
        },
        "breadcrumbs": {
            "values": [{"message": f"sent to {number}", "data": {"body": f"hi {local}"}}]
        },
    }
    scrubbed = before_send(event)
    assert scrubbed is not None
    dumped = json.dumps(scrubbed, ensure_ascii=False)
    for needle in ("977", "123 456", "123-456", "123+456", "123%20456"):
        assert needle not in dumped, needle
    assert PHONE_MASK in dumped


def test_transaction_events_scrubbed() -> None:
    scrubbed = before_send_transaction(
        {
            "type": "transaction",
            "transaction": "POST /pay +260 977 123 456",
            "extra": {"n": "0977 123 456"},
        }
    )
    assert scrubbed is not None
    assert "977" not in json.dumps(scrubbed)


def test_init_registers_transaction_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    import sentry_sdk

    captured: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: captured.update(kw))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *a, **k: None)
    settings = Settings(SENTRY_DSN="https://public@o0.ingest.invalid/0")  # type: ignore[call-arg]
    assert init_sentry(settings) is True
    assert captured["before_send"] is before_send
    assert captured["before_send_transaction"] is before_send_transaction
    assert captured["before_breadcrumb"] is before_breadcrumb
    assert captured["send_default_pii"] is False


def test_scrubber_failure_drops_event_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_obj: Any) -> Any:
        raise RuntimeError("scrubber bug")

    monkeypatch.setattr(sentry_module, "scrub", boom)
    assert before_send({"message": "+260977123456"}) is None
    assert before_send_transaction({"transaction": "x"}) is None
    assert before_breadcrumb({"message": "0977123456"}) is None


def test_deeply_nested_event_is_dropped_not_leaked() -> None:
    deep: dict[str, Any] = {"message": "0977123456"}
    for _ in range(5000):
        deep = {"extra": deep}
    assert before_send(deep) is None


def test_long_inputs_scrub_quickly() -> None:
    start = time.perf_counter()
    for text in ("0 " * 100_000, "+260" + "1 " * 50_000, "(" * 100_000, "0977" + "-" * 100_000):
        assert before_send({"message": text}) is not None
    assert time.perf_counter() - start < 5


def test_breadcrumbs_scrubbed() -> None:
    crumb = {
        "category": "http",
        "message": f"POST /orders phone={PHONE} email={EMAIL}",
        "data": {
            "authorization": BEARER,
            "address": ADDRESS,
            "note": f"contact {LOCAL_PHONE}",
        },
    }
    scrubbed = _crumb(crumb)
    assert scrubbed["data"]["authorization"] == REDACTED
    assert scrubbed["data"]["address"] == REDACTED
    assert PHONE_MASK in scrubbed["message"]
    assert EMAIL_MASK in scrubbed["message"]
    assert LOCAL_PHONE not in scrubbed["data"]["note"]
    blob = _blob(scrubbed)
    for pii in (PHONE, EMAIL, ADDRESS, "supersecrettoken", LOCAL_PHONE):
        assert pii not in blob


def test_nested_lists_scrubbed() -> None:
    event = {
        "exception": {
            "values": [
                {"type": "ValueError", "value": f"bad phone {PHONE}"},
                {"type": "KeyError", "value": f"missing {EMAIL}"},
            ]
        },
        "extra": {"recipients": [{"email": EMAIL}, {"phone": PHONE}]},
    }
    scrubbed = _sent(event)
    values = scrubbed["exception"]["values"]
    assert PHONE_MASK in values[0]["value"]
    assert EMAIL_MASK in values[1]["value"]
    assert scrubbed["extra"]["recipients"][0]["email"] == REDACTED
    assert scrubbed["extra"]["recipients"][1]["phone"] == REDACTED


def test_scrub_leaves_non_pii_scalars() -> None:
    assert scrub(42) == 42
    assert scrub(True) is True
    assert scrub(None) is None
    assert scrub("order ord-abc123 total K1,234.56") == "order ord-abc123 total K1,234.56"


def test_init_sentry_noop_without_dsn() -> None:
    settings = Settings(
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="k",
        SUPABASE_ANON_KEY="k",
    )
    assert settings.sentry_dsn == ""
    # No DSN -> must not initialise the SDK (no network, CI-safe).
    assert init_sentry(settings) is False
