"""payout_sent email: subject and body must show what actually reaches the vendor."""

from __future__ import annotations

from typing import Any

from app.services.notifications.adapters.email import render_email_html


def _render(payload: dict[str, Any]) -> tuple[str, str]:
    subject, body, _, _ = render_email_html("payout_sent", payload=payload)
    return subject, body


def test_fee_taken_off_subject_shows_net_and_body_shows_the_sum() -> None:
    subject, body = _render(
        {
            "amount_ngwee": 15000,
            "fee_ngwee": 850,
            "net_ngwee": 14150,
            "destination_label": "MTN number ending 9005",
        }
    )
    assert "K141.50" in subject
    assert "K150.00" not in subject
    assert "The transfer fee (K8.50) was taken off this payout" in body
    assert "K150.00 - K8.50 = K141.50 sent" in body
    assert "MTN number ending 9005" in body


def test_no_fee_subject_shows_the_gross_amount_and_no_fee_line() -> None:
    subject, body = _render({"amount_ngwee": 15000, "destination_label": "Airtel number"})
    assert "K150.00" in subject
    assert "transfer fee" not in body
    assert "Airtel number" in body
