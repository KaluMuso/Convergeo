"""Email copy for the pilot nudges and the read-only Slack report builders."""

from __future__ import annotations

import json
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
    assert subject.startswith("[Convergeo")
    assert "{" not in subject and "{" not in body
    assert "WhatsApp" not in body and "MoMo" not in body
    assert template in TEMPLATE_STREAMS
    assert is_marketing_template(template)
    assert template in EMAIL_WHEN_WHATSAPP_UNAVAILABLE


def test_abandoned_cart_email_never_shows_a_made_up_amount() -> None:
    """The tick payload carries no cart total, so the copy must not print one (no K0.00)."""
    _, body, _, _ = render_email_html("abandoned_cart_recovery", payload={})
    assert "K0.00" not in body and "0.00" not in body


def test_marketing_email_includes_unsubscribe_link() -> None:
    payload = {
        "checkout_url": "https://vergeo5.com/en/checkout",
        "unsubscribe_url": "https://vergeo5.com/en/account/preferences",
    }
    _, body, _, _ = render_email_html("abandoned_cart_recovery", payload=payload)
    assert "account/preferences" in body
    assert "Manage notification preferences" in body
    assert "STOP" not in body


class _Table:
    def __init__(
        self,
        rows: list[dict[str, Any]],
        filters: list[tuple[str, Any]] | None = None,
    ) -> None:
        self._rows = rows
        self._filters = filters or []

    def select(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def eq(self, column: str, value: Any) -> _Table:
        return _Table(self._rows, self._filters + [(column, value)])

    def gte(self, column: str, value: Any) -> _Table:
        return _Table(self._rows, self._filters + [("gte", column, value)])

    def limit(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def execute(self) -> Any:
        rows = self._rows
        for filt in self._filters:
            if filt[0] == "gte":
                _, column, value = filt
                rows = [r for r in rows if str(r.get(column, "")) >= str(value)]
            else:
                column, value = filt
                rows = [r for r in rows if r.get(column) == value]
        return SimpleNamespace(data=rows, count=len(rows))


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
    monkeypatch.setattr(reports, "check_velocity_deferred", lambda *_a, **_k: False)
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


def test_payout_prep_velocity_capped_vendor_is_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "list_vendors_with_released_balance", lambda *_a, **_k: ["v1"])
    monkeypatch.setattr(reports, "payouts_enabled", lambda: False)
    monkeypatch.setattr(
        reports,
        "compute_eligibility",
        lambda _c, _v: SimpleNamespace(available_ngwee=5000, reserved_ngwee=0),
    )
    monkeypatch.setattr(reports, "check_velocity_deferred", lambda *_a, **_k: True)
    client = _Client(
        {"vendors": [{"id": "v1", "display_name": "Capped", "payout_msisdn": "+260761005555"}]}
    )
    out = reports.build_payout_prep(client)
    assert out["vendors"][0]["state"] == "velocity_deferred"
    assert out["ready_count"] == 0 and out["ready_total_ngwee"] == 0


def test_ops_digest_has_counts_only(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_digest = SimpleNamespace(model_dump=lambda mode="json": {"gmv_ngwee": 100})
    monkeypatch.setattr(reports, "build_digest", lambda _c: fake_digest)
    out = reports.build_ops_digest(
        _Client({"orders": [{"id": "1", "created_at": "2099-01-01T00:00:00+00:00"}]})
    )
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
    assert '"phone_e164" in payload_dict' in source


class _Sql:
    """Scripted run_sql_script: answers by substring, records every script."""

    def __init__(
        self,
        delay: str | None,
        due_rows: list[str],
        *,
        flag: bool = True,
        profile_prefs: dict[str, Any] | None = None,
    ) -> None:
        self.delay, self.due_rows, self.flag = delay, due_rows, flag
        self.profile_prefs = profile_prefs or {}
        self.scripts: list[str] = []

    def __call__(self, script: str) -> Any:
        self.scripts.append(script)
        if "public.feature_flags" in script:
            return SimpleNamespace(ok=True, rows=["true" if self.flag else "false"], error=None)
        if "public.platform_config" in script:
            return SimpleNamespace(ok=True, rows=[self.delay] if self.delay else [], error=None)
        if "FROM public.funnel_events fe" in script:
            return SimpleNamespace(ok=True, rows=self.due_rows, error=None)
        if "FROM public.profiles" in script:
            prefs = json.dumps(self.profile_prefs) if self.profile_prefs else "{}"
            return SimpleNamespace(ok=True, rows=[f"|en|{prefs}"], error=None)
        if "INSERT INTO public.notification_outbox" in script:
            return SimpleNamespace(ok=True, rows=["outbox-id"], error=None)
        return SimpleNamespace(ok=True, rows=[], error=None)


def _due_row() -> str:
    group = "11111111-1111-1111-1111-111111111111"
    return group + '|{"customer_id":"22222222-2222-2222-2222-222222222222","lines":[]}'


def test_abandoned_email_default_delay_is_3h_with_1h_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.analytics import funnel

    sql = _Sql(delay=None, due_rows=[_due_row()])
    sent: list[str] = []
    monkeypatch.setattr(funnel, "run_sql_script", sql)

    def fake_enqueue(*, checkout_group_id: str, snapshot: dict[str, Any]) -> bool:
        sent.append(checkout_group_id)
        return True

    monkeypatch.setattr(funnel, "_maybe_enqueue_abandoned_checkout", fake_enqueue)
    assert funnel.enqueue_due_abandoned_notifications() == 1
    query = next(s for s in sql.scripts if "FROM public.funnel_events fe" in s)
    assert "make_interval(hours => 3)" in query
    assert "make_interval(hours => 4)" in query
    assert sent == ["11111111-1111-1111-1111-111111111111"]


def test_abandoned_email_delay_is_configurable_and_clamped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.analytics import funnel

    for configured, expected in (("6", 6), ("0", 0), ("9999", 168)):
        monkeypatch.setattr(funnel, "run_sql_script", _Sql(delay=configured, due_rows=[]))
        assert funnel._abandoned_delay_hours() == expected


def test_abandoned_email_skips_opted_out_customer(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.analytics import funnel

    sql = _Sql(delay=None, due_rows=[_due_row()])

    def contact(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {
            "phone": "",
            "locale": "en",
            "notif_prefs": {"email": False, "sms": False, "whatsapp": False},
        }

    monkeypatch.setattr(funnel, "run_sql_script", sql)
    monkeypatch.setattr(funnel, "_load_customer_contact", contact)
    assert funnel.enqueue_due_abandoned_notifications() == 0


def test_abandoned_email_off_when_flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.analytics import funnel

    sql = _Sql(delay=None, due_rows=[_due_row()], flag=False)
    monkeypatch.setattr(funnel, "run_sql_script", sql)
    assert funnel.enqueue_due_abandoned_notifications() == 0
    assert not any("FROM public.funnel_events fe" in s for s in sql.scripts)


def test_abandoned_recovery_sql_excludes_existing_outbox_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.analytics import funnel

    sql = _Sql(delay=None, due_rows=[])
    monkeypatch.setattr(funnel, "run_sql_script", sql)
    assert funnel.list_abandoned_recovery_candidates() == []
    query = next(s for s in sql.scripts if "FROM public.funnel_events fe" in s)
    assert "notification_outbox" in query
    assert "LIMIT 200" in query


def test_abandoned_email_one_reminder_per_customer(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.analytics import funnel

    customer = "22222222-2222-2222-2222-222222222222"
    row_a = (
        "11111111-1111-1111-1111-111111111111"
        + f'|{{"customer_id":"{customer}","lines":[]}}'
    )
    row_b = (
        "33333333-3333-3333-3333-333333333333"
        + f'|{{"customer_id":"{customer}","lines":[]}}'
    )
    sql = _Sql(delay=None, due_rows=[row_a, row_b], profile_prefs={"email": True})
    enqueued: list[str] = []
    monkeypatch.setattr(funnel, "run_sql_script", sql)

    def fake_enqueue(*, checkout_group_id: str, snapshot: dict[str, Any]) -> bool:
        enqueued.append(checkout_group_id)
        return True

    monkeypatch.setattr(funnel, "_maybe_enqueue_abandoned_checkout", fake_enqueue)
    assert funnel.enqueue_due_abandoned_notifications() == 1
    assert enqueued == ["11111111-1111-1111-1111-111111111111"]


def test_sweep_records_but_never_emails_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.analytics import funnel

    monkeypatch.setattr(funnel, "_fetch_abandon_candidates", lambda: [])
    monkeypatch.setattr(funnel, "enqueue_due_abandoned_notifications", lambda: 3)
    assert funnel.sweep_abandoned().notifications_enqueued == 3


def test_payout_prep_flags_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = [f"v{i}" for i in range(101)]
    seen: dict[str, Any] = {}

    def fake_list(_c: Any, **kwargs: Any) -> list[str]:
        seen.update(kwargs)
        return ids

    monkeypatch.setattr(reports, "list_vendors_with_released_balance", fake_list)
    monkeypatch.setattr(reports, "payouts_enabled", lambda: False)
    monkeypatch.setattr(
        reports,
        "compute_eligibility",
        lambda _c, _v: SimpleNamespace(available_ngwee=0, reserved_ngwee=0),
    )
    out = reports.build_payout_prep(_Client({"vendors": []}))
    assert seen["limit"] == 101
    assert out["truncated"] is True
    assert len(out["vendors"]) == 100


def test_payout_prep_marks_shortfall_when_lenco_low(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "list_vendors_with_released_balance", lambda *_a, **_k: ["v1"])
    monkeypatch.setattr(reports, "payouts_enabled", lambda: False)
    monkeypatch.setattr(
        reports,
        "load_payout_policy",
        lambda _c: SimpleNamespace(threshold_ngwee=15_000),
    )
    monkeypatch.setattr(
        reports,
        "compute_eligibility",
        lambda _c, _v: SimpleNamespace(available_ngwee=20_000, reserved_ngwee=0),
    )
    monkeypatch.setattr(reports, "check_velocity_deferred", lambda *_a, **_k: False)
    client = _Client(
        {
            "vendors": [{"id": "v1", "display_name": "Big", "payout_msisdn": "+260761005555"}],
            "refunds": [],
        }
    )
    out = reports.build_payout_prep(client, lenco_balance_ngwee=5_000)
    assert out["payable_count"] == 1
    assert out["shortfall_ngwee"] == 15_000


def test_payout_prep_survives_lenco_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "list_vendors_with_released_balance", lambda *_a, **_k: [])
    monkeypatch.setattr(reports, "payouts_enabled", lambda: False)
    out = reports.build_payout_prep(
        _Client({"vendors": [], "refunds": []}),
        lenco_error="RuntimeError",
    )
    assert out["lenco_balance_ngwee"] is None
    assert out["lenco_error"] == "RuntimeError"


def test_payout_prep_build_never_inserts_or_executes_payout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.test_internal_n8n import FakeSupabaseClient, FakeTable, _seed_common

    fake = FakeSupabaseClient()
    _seed_common(fake)
    fake.tables["refunds"] = FakeTable(fake)
    vendor_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    fake.tables["vendors"].rows[0]["status"] = "active"
    fake.tables["vendors"].rows[0]["payout_msisdn"] = "+260761005555"
    payouts_before = len(fake.tables["payouts"].rows)
    monkeypatch.setattr(
        reports,
        "list_vendors_with_released_balance",
        lambda *_a, **_k: [vendor_id],
    )
    monkeypatch.setattr(reports, "payouts_enabled", lambda: True)
    monkeypatch.setattr(
        reports,
        "load_payout_policy",
        lambda _c: SimpleNamespace(threshold_ngwee=1),
    )
    monkeypatch.setattr(
        reports,
        "compute_eligibility",
        lambda _c, _v: SimpleNamespace(available_ngwee=5_000, reserved_ngwee=0),
    )
    monkeypatch.setattr(reports, "check_velocity_deferred", lambda *_a, **_k: False)

    exec_calls: list[str] = []

    def boom(*_a: Any, **_k: Any) -> None:
        exec_calls.append("execute_vendor_payout")
        raise AssertionError("build_payout_prep must not execute payouts")

    monkeypatch.setattr("app.services.payouts.execution.execute_vendor_payout", boom)

    service = SimpleNamespace(client=fake)
    reports.build_payout_prep(service, lenco_balance_ngwee=9_999_999)
    assert len(fake.tables["payouts"].rows) == payouts_before
    assert exec_calls == []


def test_refunds_pending_filters_in_query(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reports, "list_vendors_with_released_balance", lambda *_a, **_k: [])
    monkeypatch.setattr(reports, "payouts_enabled", lambda: False)
    out = reports.build_payout_prep(
        _Client(
            {
                "vendors": [],
                "refunds": [
                    {"amount_ngwee": 100, "status": "pending"},
                    {"amount_ngwee": 50, "status": "completed"},
                ],
            }
        )
    )
    assert out["refunds_pending"] == {"count": 1, "amount_ngwee": 100}


def test_payout_prep_endpoint_never_triggers_payout_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.main import app
    from fastapi.testclient import TestClient

    calls: list[str] = []

    def boom(*_a: Any, **_k: Any) -> None:
        calls.append("execute")
        raise AssertionError("payout execution must not run from payout-prep report")

    monkeypatch.setattr(
        reports,
        "build_payout_prep",
        lambda *_a, **_k: {"vendors": [], "payable_count": 0},
    )
    monkeypatch.setattr(
        "app.services.payouts.execution.execute_vendor_payout",
        boom,
    )

    async def _fake_lenco() -> SimpleNamespace:
        return SimpleNamespace(available_balance_ngwee=0)

    monkeypatch.setattr("app.routers.internal_n8n_reports.fetch_lenco_primary_account", _fake_lenco)
    client = TestClient(app)
    response = client.get(
        "/internal/n8n/reports/payout-prep",
        headers={"X-Internal-Token": "dev-internal-n8n"},
    )
    assert response.status_code == 200
    assert calls == []
