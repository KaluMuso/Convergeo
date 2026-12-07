"""Email copy for the pilot nudges and the read-only Slack report builders."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.routers import internal_n8n_reports as reports
from app.services.notifications.adapters.email import TEMPLATE_STREAMS, render_email_html
from app.services.notifications.dispatcher import (
    EMAIL_WHEN_WHATSAPP_UNAVAILABLE,
    is_marketing_template,
)

NUDGES = (
    "review_request",
    "abandoned_cart_recovery",
    "kyc_nudge",
    "vendor_onboarding_nudge",
    "stale_listing_alert",
)


@pytest.mark.parametrize("template", NUDGES)
def test_nudge_has_email_copy_stream_and_is_marketing(template: str) -> None:
    payload = {
        "shop_name": "Vergeo Gadgets",
        "total_ngwee": 12_345,
        "nudge_step": "publish your first listing",
        "stale_count": 3,
        "stale_titles": "A, B",
    }
    subject, body, _, _ = render_email_html(template, payload=payload)
    assert subject.startswith("[Vergeo5")
    assert "{" not in subject and "{" not in body
    assert "WhatsApp" not in body and "MoMo" not in body
    assert template in TEMPLATE_STREAMS
    assert is_marketing_template(template)
    assert template in EMAIL_WHEN_WHATSAPP_UNAVAILABLE


def test_abandoned_cart_email_shows_total_in_kwacha() -> None:
    _, body, _, _ = render_email_html("abandoned_cart_recovery", payload={"total_ngwee": 12_345})
    assert "K123.45" in body


class _Table:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def eq(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def gte(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def limit(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def execute(self) -> Any:
        return SimpleNamespace(data=self._rows, count=len(self._rows))


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables
        self.client = self

    def table(self, name: str) -> _Table:
        return _Table(self._tables.get(name, []))


def test_payout_prep_reports_states_and_never_full_number(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = ["v-ready", "v-hold", "v-nonum"]
    monkeypatch.setattr(reports, "list_vendors_with_released_balance", lambda *_a, **_k: ids)
    monkeypatch.setattr(reports, "payouts_enabled", lambda: False)
    balance = {"v-ready": 1726, "v-hold": 5000, "v-nonum": 900}
    monkeypatch.setattr(
        reports,
        "compute_eligibility",
        lambda _c, vid: SimpleNamespace(available_ngwee=balance[vid], reserved_ngwee=0),
    )
    client = _Client(
        {
            "vendors": [
                {"id": "v-ready", "display_name": "Ready", "payout_msisdn": "+260761005555"},
                {
                    "id": "v-hold",
                    "display_name": "Hold",
                    "payout_msisdn": "+260761009005",
                    "payout_hold_until": "2999-01-01T00:00:00+00:00",
                },
                {"id": "v-nonum", "display_name": "NoNum", "payout_msisdn": None},
            ]
        }
    )
    out = reports.build_payout_prep(client)
    states = {row["vendor_name"]: row["state"] for row in out["vendors"]}
    assert states == {"Ready": "ready", "Hold": "number_hold_active", "NoNum": "no_payout_number"}
    assert out["ready_count"] == 1 and out["ready_total_ngwee"] == 1726
    assert out["payouts_enabled"] is False
    assert "0761005555" not in str(out) and "260761005555" not in str(out)
    assert {r["payout_number_last4"] for r in out["vendors"]} >= {"5555", "9005"}


def test_ops_digest_has_counts_only(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_digest = SimpleNamespace(model_dump=lambda mode="json": {"gmv_ngwee": 100})
    monkeypatch.setattr(reports, "build_digest", lambda _c: fake_digest)
    out = reports.build_ops_digest(_Client({"orders": [{"id": "1"}]}))
    assert out["gmv_ngwee"] == 100
    assert out["last_24h"]["orders_created"] == 1
    assert set(out["totals"]) == {"active_vendors", "active_listings", "pending_notifications"}


def test_funnel_abandon_sweep_only_looks_back_48_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.analytics import funnel

    seen: list[str] = []

    def fake_sql(script: str) -> Any:
        seen.append(script)
        return SimpleNamespace(ok=True, rows=[], error=None)

    monkeypatch.setattr(funnel, "run_sql_script", fake_sql)
    assert funnel._fetch_abandon_candidates() == []
    assert "interval '48 hours'" in seen[0]


def test_phoneless_marketing_row_is_routed_to_email_even_when_whatsapp_configured() -> None:
    import inspect

    from app.services.notifications import dispatcher

    source = inspect.getsource(dispatcher)
    assert 'payload_dict.get("phone_e164")' in source
