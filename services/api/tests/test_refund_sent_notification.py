"""refund_sent: customer told once when the refund payout reached the paying number."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.notifications import lifecycle
from app.services.notifications.templates.whatsapp import render_whatsapp_template
from tests.test_event_wiring import (
    CUSTOMER_ID,
    ORDER_ID,
    VENDOR_ID,
    VENDOR_OWNER_ID,
    _FakeClient,
    _FakeTable,
    _outbox,
)

PAYOUT_ID = "77777777-7777-7777-7777-777777777777"
REFUND_ID = "66666666-6666-6666-6666-666666666666"


def _client(*, flag: bool | None = True) -> _FakeClient:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    client.tables["payouts"] = _FakeTable()
    client.tables["refunds"] = _FakeTable()
    client.tables["feature_flags"] = _FakeTable()
    if flag is not None:
        client.tables["feature_flags"].rows.append(
            {"flag": lifecycle.REFUND_SENT_FLAG, "enabled": flag}
        )
    client.tables["vendors"].rows.append(
        {"id": VENDOR_ID, "owner_user_id": VENDOR_OWNER_ID, "payout_msisdn": "+260971231234"}
    )
    client.tables["orders"].rows.append(
        {"id": ORDER_ID, "vendor_id": VENDOR_ID, "customer_id": CUSTOMER_ID}
    )
    client.tables["refunds"].rows.append({"id": REFUND_ID, "order_id": ORDER_ID})
    client.tables["payouts"].rows.append(
        {
            "id": PAYOUT_ID,
            "vendor_id": VENDOR_ID,
            "amount_ngwee": 25000,
            "resolve_snapshot": {
                "kind": "customer_refund",
                "refund_id": REFUND_ID,
                "customer_momo": "+260961119005",
                "rail": "mtn",
            },
        }
    )
    return client


def _fire(client: Any, *, sent: bool = True) -> None:
    lifecycle.notify_vendor_payout(PAYOUT_ID, sent=sent, client=client)


def test_refund_sent_enqueued_once_to_customer_with_masked_destination() -> None:
    client = _client()
    _fire(client)
    _fire(client)  # retry of the same payout is a no-op
    rows = _outbox(client)
    assert [r["template"] for r in rows] == ["refund_sent"]
    payload = rows[0]["payload"]
    assert payload["recipient_id"] == CUSTOMER_ID
    assert payload["amount_ngwee"] == 25000
    assert payload["destination_label"] == "MTN number ending 9005"
    assert "260961119005" not in str(payload)


@pytest.mark.parametrize("flag", [None, False])
def test_flag_off_or_missing_sends_nothing(flag: bool | None) -> None:
    client = _client(flag=flag)
    _fire(client)
    assert _outbox(client) == []


def test_failed_refund_payout_sends_nothing() -> None:
    client = _client()
    _fire(client, sent=False)
    assert _outbox(client) == []


def test_missing_refund_row_is_swallowed() -> None:
    client = _client()
    client.tables["refunds"].rows.clear()
    _fire(client)
    assert _outbox(client) == []


def test_whatsapp_variables_use_formatk() -> None:
    rendered = render_whatsapp_template(
        "refund_sent",
        {
            "to": "+260971234567",
            "locale": "en",
            "order_reference": "ABCD1234",
            "amount_ngwee": 25000,
            "destination_label": "MTN number ending 9005",
        },
    )
    assert rendered.body_parameters == ("K250.00", "ABCD1234", "MTN number ending 9005")


def test_float_amount_is_rejected() -> None:
    with pytest.raises(ValueError):
        render_whatsapp_template(
            "refund_sent",
            {"to": "+260971234567", "order_reference": "X", "amount_ngwee": 250.0},
        )


def test_production_completion_path_sends_refund_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real success path (payouts.retry) must reach the notification, not just the helper."""
    from app.services.payouts import retry

    client = _client()
    client.tables["refunds"].rows[0]["payout_ref"] = PAYOUT_ID
    monkeypatch.setattr(retry, "complete_refund_from_provider_payout", lambda *a, **k: True)
    monkeypatch.setattr(
        "app.services.events.refund_jobs.sync_event_refund_job_for_refund",
        lambda *a, **k: None,
    )
    service = type("S", (), {"client": client})()
    retry._notify_customer_refund_paid(service, payout_id=PAYOUT_ID, provider_status="successful")
    retry._notify_customer_refund_paid(service, payout_id=PAYOUT_ID, provider_status="successful")
    assert [r["template"] for r in _outbox(client)] == ["refund_sent"]
