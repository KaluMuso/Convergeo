"""Flagged vendor nudges (photos, no stock, finish ID) and the stale-listing admin line.

Failure paths: a flag that is off enqueues nothing, a second nudge inside 7 days is
refused, a vendor who switched email off is never queued, and one vendor's listings,
dedupe rows and recipient never leak into another vendor's nudge.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from app.main import create_app
from app.routers import internal_n8n_reports as reports
from app.services.notifications import vendor_nudges
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.dispatcher import (
    EMAIL_ONLY_TEMPLATES,
    EMAIL_WHEN_WHATSAPP_UNAVAILABLE,
    is_marketing_template,
)
from app.services.notifications.inventory import in_app_spec
from app.services.notifications.templates.email_catalog import CATALOG
from fastapi.testclient import TestClient
from tests.test_internal_n8n import (
    VALID_TOKEN,
    FakeSupabaseClient,
    FakeTable,
    _mock_supabase,
    _stale_iso,
)

HEADERS = {"X-Internal-Token": VALID_TOKEN}
TICK = "/internal/n8n/vendor-nudges/tick"
PREVIEW = "/internal/n8n/vendor-nudges"
OWNER_A = "11111111-1111-1111-1111-11111111111a"
OWNER_B = "11111111-1111-1111-1111-11111111111b"
VENDOR_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
NUDGE_TEMPLATES = (
    "vendor_nudge_add_photos",
    "vendor_nudge_no_stock",
    "vendor_nudge_finish_id",
)
MESSAGES = Path(__file__).resolve().parents[3] / "packages" / "i18n" / "messages"


@pytest.fixture
def fake() -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    for name in ("listing_images", "product_images"):
        client.tables[name] = FakeTable(client)
    return client


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> TestClient:
    monkeypatch.setenv("INTERNAL_N8N_TOKEN", VALID_TOKEN)
    _mock_supabase(monkeypatch, fake)
    return TestClient(create_app(), raise_server_exceptions=False)


def _flag(fake: FakeSupabaseClient, flag: str, enabled: bool = True) -> None:
    fake.tables["feature_flags"].rows.append({"flag": flag, "enabled": enabled})


def _vendor(
    fake: FakeSupabaseClient,
    vendor_id: str,
    owner: str,
    *,
    status: str = "active",
    created_hours_ago: int = 24 * 5,
    prefs: dict[str, Any] | None = None,
) -> None:
    fake.tables["profiles"].rows.append(
        {"id": owner, "locale": "en", "notif_prefs": prefs or {}, "phone": "+260971111111"}
    )
    fake.tables["vendors"].rows.append(
        {
            "id": vendor_id,
            "owner_user_id": owner,
            "display_name": f"Shop {vendor_id[0]}",
            "status": status,
            "created_at": _stale_iso(created_hours_ago),
        }
    )


def _listing(
    fake: FakeSupabaseClient,
    listing_id: str,
    vendor_id: str,
    *,
    title: str,
    stock_qty: int | None = 3,
    photos: int = 0,
    stock_mode: str = "tracked",
) -> None:
    fake.tables["vendor_listings"].rows.append(
        {
            "id": listing_id,
            "vendor_id": vendor_id,
            "title_override": title,
            "status": "active",
            "stock_mode": stock_mode,
            "stock_qty": stock_qty,
            "created_at": _stale_iso(48),
            "updated_at": _stale_iso(2),
        }
    )
    for position in range(1, photos + 1):
        fake.tables["listing_images"].rows.append(
            {"id": f"{listing_id}-{position}", "listing_id": listing_id, "position": position}
        )


def _tick(api: TestClient) -> dict[str, Any]:
    response = api.post(TICK, headers=HEADERS)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    assert body["count"] == len(body["items"]) == body["enqueued"] + body["skipped"]
    return body


def _outbox(fake: FakeSupabaseClient) -> list[dict[str, Any]]:
    return fake.tables["notification_outbox"].rows


def _prior_nudge(
    fake: FakeSupabaseClient,
    *,
    template: str,
    vendor_id: str,
    day_suffix: str,
    days_ago_created: int = 0,
) -> None:
    _outbox(fake).append(
        {
            "dedupe_key": f"{template}:{vendor_id}-{day_suffix}:email",
            "template": template,
            "created_at": (datetime.now(UTC) - timedelta(days=days_ago_created)).isoformat(),
            "status": "sent",
        }
    )


# --- Flags --------------------------------------------------------------------------------


def test_all_flags_off_enqueue_nothing(api: TestClient, fake: FakeSupabaseClient) -> None:
    _vendor(fake, VENDOR_A, OWNER_A, status="draft")
    _listing(fake, "l-1", VENDOR_A, title="Kettle", stock_qty=0)
    body = _tick(api)
    assert (body["count"], body["enqueued"]) == (0, 0)
    assert body["flags"] == {"add_photos": False, "no_stock": False, "finish_id": False}
    assert _outbox(fake) == []


def test_explicitly_disabled_flag_enqueues_nothing(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    _flag(fake, "vendor_nudge_add_photos", enabled=False)
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Kettle")
    assert _tick(api)["count"] == 0
    assert _outbox(fake) == []


def test_each_flag_only_turns_on_its_own_nudge(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Kettle", stock_qty=0, photos=0)
    body = _tick(api)
    assert [i["nudge"] for i in body["items"]] == ["no_stock"]
    [row] = _outbox(fake)
    assert row["template"] == "vendor_nudge_no_stock"


def test_preview_lists_candidates_with_flags_off_but_enqueues_nothing(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Kettle", stock_qty=0)
    body = api.get(PREVIEW, headers=HEADERS).json()
    assert sorted(i["nudge"] for i in body["items"]) == ["add_photos", "no_stock"]
    assert all(i["flag_enabled"] is False for i in body["items"])
    assert _outbox(fake) == []


def test_tick_requires_token(api: TestClient) -> None:
    assert api.post(TICK).status_code == 401
    assert api.get(PREVIEW).status_code == 401


# --- Selection ----------------------------------------------------------------------------


def test_candidate_window_pages_past_nudged_vendors(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient
) -> None:
    """The first ``_CANDIDATE_LIMIT`` rows must not hide vendors beyond that window."""
    monkeypatch.setattr(vendor_nudges, "BATCH_LIMIT", 10)
    _flag(fake, "vendor_nudge_add_photos")
    fake.tables["profiles"].rows.append({"id": OWNER_A, "locale": "en", "notif_prefs": {}})
    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y%m%d")
    for i in range(1200):
        vendor_id = f"{i:08x}-0000-4000-8000-000000000001"
        fake.tables["vendors"].rows.append(
            {
                "id": vendor_id,
                "owner_user_id": OWNER_A,
                "display_name": f"Shop {i}",
                "status": "active",
                "created_at": _stale_iso(48),
            }
        )
        fake.tables["vendor_listings"].rows.append(
            {
                "id": f"{i:08x}-0000-4000-8000-000000000002",
                "vendor_id": vendor_id,
                "title_override": f"Item {i}",
                "status": "active",
                "stock_mode": "tracked",
                "stock_qty": 3,
                "created_at": (
                    datetime.now(UTC) - timedelta(days=60, minutes=1200 - i)
                ).isoformat(),
                "updated_at": _stale_iso(2),
            }
        )
        if i < 1000:
            fake.tables["notification_outbox"].rows.append(
                {
                    "dedupe_key": f"vendor_nudge_add_photos:{vendor_id}-{yesterday}:email",
                    "template": "vendor_nudge_add_photos",
                    "created_at": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
                    "status": "sent",
                }
            )
    service = type("S", (), {"client": fake})()
    items, _ = vendor_nudges.fetch_vendor_nudges(service, only_enabled=True)
    photo_items = [i for i in items if i["nudge"] == "add_photos"]
    assert len(photo_items) == 10
    assert all(int(i["vendor_id"].split("-", 1)[0], 16) >= 1000 for i in photo_items)


def test_recently_nudged_queries_template_window_not_newest_cap(
    fake: FakeSupabaseClient,
) -> None:
    template = "vendor_nudge_add_photos"
    today = datetime.now(UTC).strftime("%Y%m%d")
    for index in range(5001):
        fake.tables["notification_outbox"].rows.append(
            {
                "dedupe_key": f"{template}:noise-{index}-{today}:email",
                "template": template,
                "created_at": datetime.now(UTC).isoformat(),
            }
        )
    fake.tables["notification_outbox"].rows.append(
        {
            "dedupe_key": f"{template}:{VENDOR_A}-{today}:email",
            "template": template,
            "created_at": (datetime.now(UTC) - timedelta(days=2)).isoformat(),
        }
    )
    service = type("S", (), {"client": fake})()
    assert VENDOR_A in vendor_nudges.recently_nudged(
        service, template, now=datetime.now(UTC)
    )


def test_add_photos_counts_only_photo_less_active_listings(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    _flag(fake, "vendor_nudge_add_photos")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Kettle")
    _listing(fake, "l-2", VENDOR_A, title="Iron")
    _listing(fake, "l-3", VENDOR_A, title="Has photo", photos=2)
    [item] = _tick(api)["items"]
    assert item["listing_count"] == 2
    assert "Has photo" not in item["listing_titles"]
    [row] = _outbox(fake)
    assert row["channel"] == "email"
    assert row["dedupe_key"].startswith(f"vendor_nudge_add_photos:{VENDOR_A}-")


def test_add_photos_respects_canonical_photos_when_that_flag_is_on(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    _flag(fake, "vendor_nudge_add_photos")
    _flag(fake, "shared_canonical_photos")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Phone")
    fake.tables["vendor_listings"].rows[-1]["product_id"] = "p-1"
    fake.tables["product_images"].rows.append({"product_id": "p-1"})
    assert _tick(api)["count"] == 0


def test_no_stock_ignores_always_available_and_stocked(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    _listing(fake, "l-2", VENDOR_A, title="Stocked", stock_qty=4)
    _listing(fake, "l-3", VENDOR_A, title="Service", stock_qty=0, stock_mode="always_available")
    [item] = _tick(api)["items"]
    assert (item["listing_count"], item["listing_titles"]) == (1, "Empty")


def test_inactive_vendor_gets_no_listing_nudges(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_add_photos")
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A, status="suspended")
    _listing(fake, "l-1", VENDOR_A, title="Kettle", stock_qty=0)
    assert _tick(api)["count"] == 0


@pytest.mark.parametrize(
    ("kyc", "created_hours_ago", "expected"),
    [
        (None, 48, True),
        (None, 3, False),  # under 24h old
        (None, 24 * 40, False),  # past the 30-day window
        ({"status": "submitted", "updated_at": _stale_iso(72)}, 48, False),
        ({"status": "under_review", "updated_at": _stale_iso(72)}, 48, False),
        ({"status": "rejected", "updated_at": _stale_iso(30)}, 48, True),
        ({"status": "rejected", "updated_at": _stale_iso(2)}, 48, False),
    ],
)
def test_finish_id_selection(
    api: TestClient,
    fake: FakeSupabaseClient,
    kyc: dict[str, Any] | None,
    created_hours_ago: int,
    expected: bool,
) -> None:
    _flag(fake, "vendor_nudge_finish_id")
    _vendor(fake, VENDOR_A, OWNER_A, status="pending_kyc", created_hours_ago=created_hours_ago)
    if kyc is not None:
        fake.tables["kyc_records"].rows.append({"vendor_id": VENDOR_A, **kyc})
    assert (_tick(api)["count"] == 1) is expected


def test_finish_id_flag_replaces_onboarding_kyc_step(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    _vendor(fake, VENDOR_A, OWNER_A, status="draft", created_hours_ago=48)
    fake.tables["vendors"].rows[0]["payout_msisdn"] = None
    onboarding = "/internal/n8n/onboarding-nudges"
    assert api.get(onboarding, headers=HEADERS).json()["items"][0]["step"] == "kyc"
    _flag(fake, "vendor_nudge_finish_id")
    assert api.get(onboarding, headers=HEADERS).json()["count"] == 0
    assert [i["nudge"] for i in _tick(api)["items"]] == ["finish_id"]


# --- Dedupe (max one per vendor per type per 7 days) ----------------------------------------


def test_second_tick_same_day_is_refused(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    assert _tick(api)["enqueued"] == 1
    again = _tick(api)
    assert (again["count"], again["enqueued"]) == (0, 0)
    assert len(_outbox(fake)) == 1


def test_same_day_race_is_stopped_by_the_unique_key(
    api: TestClient, fake: FakeSupabaseClient
) -> None:
    """Two candidates lists built before either insert: the second insert is a no-op."""
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    service = type("S", (), {"client": fake})()
    items, _ = vendor_nudges.fetch_vendor_nudges(service, only_enabled=True)
    assert vendor_nudges.enqueue_vendor_nudges(service, items) == (1, 0)
    assert vendor_nudges.enqueue_vendor_nudges(service, items) == (0, 1)


@pytest.mark.parametrize(("days_ago", "allowed"), [(1, False), (6, False), (7, True), (12, True)])
def test_seven_day_window(
    api: TestClient, fake: FakeSupabaseClient, days_ago: int, allowed: bool
) -> None:
    _flag(fake, "vendor_nudge_add_photos")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Kettle")
    earlier = (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y%m%d")
    _prior_nudge(
        fake,
        template="vendor_nudge_add_photos",
        vendor_id=VENDOR_A,
        day_suffix=earlier,
        days_ago_created=days_ago,
    )
    assert (_tick(api)["enqueued"] == 1) is allowed


def test_dedupe_is_per_type(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_add_photos")
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    today = datetime.now(UTC).strftime("%Y%m%d")
    _prior_nudge(
        fake,
        template="vendor_nudge_no_stock",
        vendor_id=VENDOR_A,
        day_suffix=today,
    )
    assert [i["nudge"] for i in _tick(api)["items"]] == ["add_photos"]


# --- Consent -----------------------------------------------------------------------------


def test_email_opt_out_is_never_queued(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A, prefs={"email": False})
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    assert _tick(api)["count"] == 0
    assert _outbox(fake) == []


def test_vendor_without_profile_is_skipped(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    fake.tables["profiles"].rows.clear()
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    assert _tick(api)["count"] == 0


# --- Vendor isolation --------------------------------------------------------------------


def test_vendor_isolation(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_add_photos")
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _vendor(fake, VENDOR_B, OWNER_B)
    _listing(fake, "a-1", VENDOR_A, title="A kettle", stock_qty=0)
    _listing(fake, "a-2", VENDOR_A, title="A iron", stock_qty=5)
    _listing(fake, "b-1", VENDOR_B, title="B radio", stock_qty=2, photos=1)
    _listing(fake, "b-2", VENDOR_B, title="B fan", stock_qty=0, photos=1)
    # Vendor B was nudged about stock yesterday; that must not block vendor A.
    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y%m%d")
    _prior_nudge(
        fake,
        template="vendor_nudge_no_stock",
        vendor_id=VENDOR_B,
        day_suffix=yesterday,
        days_ago_created=1,
    )
    items = _tick(api)["items"]
    by_key = {(i["nudge"], i["vendor_id"]): i for i in items}
    assert set(by_key) == {("add_photos", VENDOR_A), ("no_stock", VENDOR_A)}
    for item in items:
        assert item["recipient_id"] == OWNER_A
        assert "B " not in item["listing_titles"]
    assert by_key[("add_photos", VENDOR_A)]["listing_count"] == 2
    assert by_key[("no_stock", VENDOR_A)]["listing_titles"] == "A kettle"
    for row in _outbox(fake)[1:]:
        assert row["payload"]["recipient_id"] == OWNER_A
        assert VENDOR_B not in row["dedupe_key"]


def test_payload_carries_no_phone(api: TestClient, fake: FakeSupabaseClient) -> None:
    _flag(fake, "vendor_nudge_no_stock")
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "l-1", VENDOR_A, title="Empty", stock_qty=0)
    _tick(api)
    assert "+2609" not in json.dumps(_outbox(fake))


# --- Copy, channels, in-app, i18n --------------------------------------------------------


@pytest.mark.parametrize("template", NUDGE_TEMPLATES)
def test_nudges_are_email_only_marketing(template: str) -> None:
    assert is_marketing_template(template)
    assert template in EMAIL_ONLY_TEMPLATES
    assert template in EMAIL_WHEN_WHATSAPP_UNAVAILABLE


@pytest.mark.parametrize("template", (*NUDGE_TEMPLATES, "stale_listing_alert"))
def test_email_copy_is_plain_convergeo(template: str) -> None:
    payload = {
        "shop_name": "Mwila Shop",
        "listing_count": 1,
        "listing_titles": "Kettle",
        "stale_count": 2,
        "stale_titles": "A, B",
    }
    subject, body, _, _ = render_email_html(template, payload=payload)
    assert "Convergeo" in subject + body
    assert "{" not in subject + body
    assert "WhatsApp" not in body and "MoMo" not in body
    if template != "vendor_nudge_finish_id" and template != "stale_listing_alert":
        assert "1 of your listings" in body and "has no" in body


def test_listing_verb_plural() -> None:
    _, body, _, _ = render_email_html(
        "vendor_nudge_no_stock", payload={"listing_count": 3, "listing_titles": "A, B, C"}
    )
    assert "3 of your listings on Convergeo have no stock" in body


@pytest.mark.parametrize("template", (*NUDGE_TEMPLATES, "stale_listing_alert"))
def test_in_app_row_and_keys_in_every_locale(template: str) -> None:
    spec = in_app_spec(template, {"listing_count": 4, "stale_count": 4}, "owner-1")
    assert spec is not None
    assert spec["audience"] == "vendor"
    assert spec["i18n_key"] == f"notifications.inApp.vendor.{template}"
    assert spec["params"] == {"count": 4}
    for locale in ("en", "bem", "nya", "fr", "zh"):
        messages = json.loads((MESSAGES / locale / "notifications.json").read_text("utf-8"))
        assert template in messages["inApp"]["vendor"], (locale, template)


@pytest.mark.parametrize("template", (*NUDGE_TEMPLATES, "stale_listing_alert"))
def test_email_keys_mirror_python_copy_and_vernacular_placeholders(template: str) -> None:
    _, subject, body = CATALOG[template]
    en = json.loads((MESSAGES / "en" / "notifications.json").read_text("utf-8"))
    assert en["email"][template] == {"subject": subject, "body": body}
    for locale in ("bem", "nya"):
        messages = json.loads((MESSAGES / locale / "notifications.json").read_text("utf-8"))
        assert messages["email"][template]["subject"] == f"⚠ {subject}"
        assert messages["inApp"]["vendor"][template].startswith("⚠ ")


# --- Stale listings: admin digest line ---------------------------------------------------


def test_stale_tick_returns_admin_digest_line(api: TestClient, fake: FakeSupabaseClient) -> None:
    _vendor(fake, VENDOR_A, OWNER_A)
    _vendor(fake, VENDOR_B, OWNER_B)
    for listing_id, vendor_id in (("a-1", VENDOR_A), ("a-2", VENDOR_A), ("b-1", VENDOR_B)):
        _listing(fake, listing_id, vendor_id, title="Old")
        fake.tables["vendor_listings"].rows[-1]["updated_at"] = _stale_iso(24 * 40)
    _listing(fake, "fresh", VENDOR_B, title="Fresh")
    body = api.post("/internal/n8n/stale-listings/tick", headers=HEADERS).json()
    assert body["summary"] == {
        "days": 30,
        "listing_count": 3,
        "vendor_count": 2,
        "truncated": False,
    }
    assert body["admin_digest_line"] == (
        "Stale listings: 3 active listings in 2 shops with no stock or price update "
        "for 30+ days; 2 shops emailed this run."
    )
    assert body["enqueued"] == 2
    again = api.post("/internal/n8n/stale-listings/tick", headers=HEADERS).json()
    assert again["admin_digest_line"].endswith("; 0 shops emailed this run.")


def test_ops_digest_includes_stale_line(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        reports,
        "build_digest",
        lambda _c: SimpleNamespace(model_dump=lambda mode="json": {"gmv_ngwee": 0}),
    )
    _vendor(fake, VENDOR_A, OWNER_A)
    _listing(fake, "a-1", VENDOR_A, title="Old")
    fake.tables["vendor_listings"].rows[-1]["updated_at"] = _stale_iso(24 * 40)
    service = type("S", (), {"client": fake})()
    out = reports.build_ops_digest(service)
    assert out["stale_listings"]["listing_count"] == 1
    assert out["stale_listings"]["line"].startswith("Stale listings: 1 active listing in 1 shop ")
    assert "@" not in json.dumps(out["stale_listings"])
