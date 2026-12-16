"""ai_photo_listing: flag off, proposal only, no prices, ownership, quotas, provider failure."""

# ruff: noqa: F811
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services.admin_category_ai.clients import OpenRouterBadReply
from app.services.ai_media import costs, flags, photo_listing
from fastapi.testclient import TestClient
from tests.test_listing_ai_assist import (  # noqa: F401  (fixtures)
    AUTH,
    VENDOR_ID,
    Query,
    Store,
    _roles,
    client,
    store,
)

IMAGE_ID = "55555555-5555-4555-8555-555555555555"
VISION = {
    "name": "Blue 20L water bottle",
    "category": "Home & kitchen",
    "brand": "Acme",
    "spec": {"Capacity": "20L", "Price": "K50"},
    "variant_groups": [{"name": "Colour", "values": ["Blue", "K10 extra"]}],
}
URL = "/vendor/ai-media/photo-listing"


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("CLOUDINARY_URL", "cloudinary://key:secret@democloud")
    orig = Query.execute

    def execute(self: Query) -> MagicMock:
        n = self._name
        if n == "listing_images":
            return MagicMock(
                data={"id": IMAGE_ID, "listing_id": "l1", "cloudinary_public_id": "listings/a"}
            )
        if n == "vendor_listings" and any(k == "id" and v == "l1" for k, v in self._filters):
            owner = getattr(self._s, "listing_owner", VENDOR_ID)
            return MagicMock(data={"id": "l1", "vendor_id": owner})
        return orig(self)

    monkeypatch.setattr(Query, "execute", execute)


def _on(store: Store, *names: str) -> None:
    store.feature_flags += [{"flag": n, "enabled": True} for n in names]


def _vision(monkeypatch: pytest.MonkeyPatch, parsed: Any = None) -> AsyncMock:
    mock = AsyncMock(return_value=(parsed or VISION, "openai/gpt-4o-mini", 8500))
    monkeypatch.setattr("app.services.ai_media.vision.call_openrouter_vision", mock)
    return mock


def test_flag_off_is_404_and_provider_untouched(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    mock = _vision(monkeypatch)
    res = client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID})
    assert res.status_code == 404
    mock.assert_not_called()
    assert store.text_spend == [] and store.suggestions == []


def test_flag_off_is_404_even_without_cloudinary_url(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    monkeypatch.delenv("CLOUDINARY_URL", raising=False)
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 404
    mock.assert_not_called()


def test_flag_on_without_cloudinary_url_is_502_and_free(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    monkeypatch.delenv("CLOUDINARY_URL", raising=False)
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 502
    mock.assert_not_called()
    assert store.text_spend == []


def test_master_switch_off_also_blocks(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    store.feature_flags[0]["enabled"] = False  # admin_ai_assist
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 404
    mock.assert_not_called()


def test_features_endpoint_all_false_by_default(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    res = client.get("/vendor/ai-media/features", headers=AUTH)
    assert res.status_code == 200
    assert set(res.json()["features"]) == set(flags.ALL_FLAGS)
    assert not any(res.json()["features"].values())


def test_proposal_only_prices_scrubbed_and_audited(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    mock = _vision(monkeypatch)
    res = client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["name"] == "Blue 20L water bottle" and data["review_required"] is True
    assert "Price" not in data["spec"] and data["spec"]["Capacity"] == "20L"
    assert data["variant_groups"][0]["values"] == ["Blue"]
    # The image URL sent to the model is a small delivery URL, never the original upload.
    assert "w_768" in mock.call_args.kwargs["image_url"]
    row = store.suggestions[0]
    assert row["status"] == "proposed" and row["output"]["feature"] == "photo_listing"
    assert store.text_spend[0]["total_usd_micros"] > 0
    assert store.cost_log[0]["action"] == "ai_photo_listing"


def test_other_vendors_image_is_404(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    store.listing_owner = "99999999-9999-4999-8999-999999999999"  # type: ignore[attr-defined]
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 404
    mock.assert_not_called()


def test_vendor_daily_quota_exhausted(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    mock = _vision(monkeypatch)
    store.rate_allowed = False
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 429
    mock.assert_not_called()


def test_monthly_kill_switch_blocks(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    from app.services.admin_category_ai.guard import current_month_key

    store.text_spend.append(
        {"month_key": current_month_key(), "total_usd_micros": 10_000_000, "killed_at": "x"}
    )
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 503
    mock.assert_not_called()


def test_provider_failure_logged_no_suggestion(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    mock = AsyncMock(side_effect=OpenRouterBadReply("bad", tokens=100, model="m"))
    monkeypatch.setattr("app.services.ai_media.vision.call_openrouter_vision", mock)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 502
    assert store.suggestions == []
    assert store.cost_log[-1]["outcome"] == "failure"
    assert store.text_spend[0]["total_usd_micros"] > 0  # charged reply still counted


def test_unusable_name_is_422(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    _vision(monkeypatch, {"name": "Only K50", "spec": {}})
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 422
    assert store.suggestions == []


def test_admin_costs_lists_all_five(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "admin")
    res = client.get("/admin/ai-media/costs", headers=AUTH)
    assert res.status_code == 200
    assert [c["flag"] for c in res.json()["costs"]] == list(flags.ALL_FLAGS)
    assert [c["flag"] for c in costs.cost_table()] == list(costs.COSTS)


def test_delivery_url_is_small_and_signed_out_of_secret() -> None:
    url = photo_listing.delivery_url("listings/a", "cloudinary://k:s3cr3t@democloud")
    assert url.startswith("https://res.cloudinary.com/democloud/") and "s3cr3t" not in url


def test_fresh_upload_in_own_folder_is_accepted(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    mock = _vision(monkeypatch)
    pid = f"listings/{VENDOR_ID}/abc123"
    res = client.post(URL, headers=AUTH, json={"cloudinary_public_id": pid})
    assert res.status_code == 200, res.text
    assert pid in mock.call_args.kwargs["image_url"]


@pytest.mark.parametrize(
    "pid",
    [
        "listings/99999999-9999-4999-8999-999999999999/abc",
        f"listings/{VENDOR_ID}/../other/abc",
        "categories/icons/x",
    ],
)
def test_upload_outside_own_folder_is_404(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch, pid: str
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"cloudinary_public_id": pid}).status_code == 404
    mock.assert_not_called()


def test_exactly_one_source_required(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    assert client.post(URL, headers=AUTH, json={}).status_code == 422
    both = {"image_id": IMAGE_ID, "cloudinary_public_id": "x"}
    assert client.post(URL, headers=AUTH, json=both).status_code == 422


def test_flag_read_error_means_off_and_no_quota_used(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    monkeypatch.setattr(flags, "_flag_row", lambda c, f: False)
    mock = _vision(monkeypatch)
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 404
    mock.assert_not_called()


@pytest.mark.parametrize(
    "suffix", ["%2e%2e/x", "a/./b", "a//b", "a?x=1", "a#b", "a\\b", "../x", "a b"]
)
def test_odd_public_ids_rejected(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    mock = _vision(monkeypatch)
    pid = f"listings/{VENDOR_ID}/{suffix}"
    assert client.post(URL, headers=AUTH, json={"cloudinary_public_id": pid}).status_code == 404
    mock.assert_not_called()


def test_missing_api_key_does_not_burn_quota(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    store.rate_allowed = False  # would 429 if quota were consumed first
    res = client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID})
    assert res.status_code == 503


def test_contact_details_in_output_are_dropped(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    _vision(
        monkeypatch,
        {
            "name": "Bottle",
            "brand": "call +260 971 715 270",
            "spec": {"Shop": "www.example.com", "Capacity": "20L"},
        },
    )
    data = client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).json()
    assert data["brand"] == "" and data["spec"] == {"Capacity": "20L"}


def test_charged_empty_choices_still_counted(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _on(store, flags.PHOTO_LISTING)
    monkeypatch.setattr(
        "app.services.ai_media.vision.call_openrouter_vision",
        AsyncMock(side_effect=OpenRouterBadReply("no choices", tokens=500, model="m")),
    )
    assert client.post(URL, headers=AUTH, json={"image_id": IMAGE_ID}).status_code == 502
    assert store.text_spend[0]["total_usd_micros"] > 0
