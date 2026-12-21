"""Listing AI assist: caps, quotas, review-only, no prices, admin-only web lookup."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.core.ratelimit import BumpResult  # noqa: F401  (import check only)
from app.main import create_app
from app.services.listing_ai_assist import prompts
from fastapi.testclient import TestClient
from tests.test_admin_category_ai import FakeQuery as _BaseQuery
from tests.test_admin_category_ai import FakeStore as _BaseStore

USER_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "22222222-2222-2222-2222-222222222222"
PRODUCT_ID = "33333333-3333-4333-8333-333333333333"
AUTH = {"Authorization": "Bearer valid.jwt.token"}
GOOD = {
    "description": "A sturdy 20L water bottle. Costs K50 at most shops. Great for camping.",
    "spec": {"Capacity": "20L", "Price": "K50", "Material": "HDPE"},
    "variant_groups": [
        {"name": "Colour", "values": ["Blue", "Red", "K10 extra"]},
        {"name": "Price tier", "values": ["cheap"]},
    ],
}


class Store(_BaseStore):
    def __init__(self) -> None:
        super().__init__()
        self.text_spend: list[dict[str, Any]] = []
        self.suggestions: list[dict[str, Any]] = []
        self.platform_config += [
            {"key": "ai_assist_monthly_text_cap_usd", "value": 10},
            {"key": "ai_assist_vendor_daily_text_quota", "value": 20},
        ]
        self.rate_allowed = True
        self.audit: list[dict[str, Any]] = []


class Query(_BaseQuery):
    def __init__(self, store: Store, name: str) -> None:
        super().__init__(store, name)
        self._s = store
        self._update: dict[str, Any] | None = None

    def update(self, payload: dict[str, Any]) -> Query:
        self._update = payload
        return self

    def execute(self) -> MagicMock:
        n = self._name
        if n == "audit_log" and self._insert:
            self._s.audit.append(self._insert)
            return MagicMock(data=[{"id": "a1", **self._insert}])
        if n == "vendors":
            return MagicMock(
                data={"id": VENDOR_ID, "owner_user_id": USER_ID, "status": "active", "kyc_tier": 1}
            )
        if n == "products":
            return MagicMock(
                data={
                    "id": PRODUCT_ID,
                    "name": "Phone X",
                    "brand": "Acme",
                    "spec": {"RAM": "4GB"},
                    "status": "active",
                }
            )
        if n == "vendor_listings":
            return MagicMock(data=[{"id": "l1"}, {"id": "l2"}])
        if n == "ai_assist_spend_monthly":
            if self._insert:
                if self._s.text_spend:
                    self._s.text_spend[0].update(self._insert)
                else:
                    self._s.text_spend.append(dict(self._insert))
                return MagicMock(data=[self._insert])
            return MagicMock(data=self._s.text_spend[0] if self._s.text_spend else None)
        if n == "ai_assist_suggestions":
            if self._insert:
                row = {
                    **self._insert,
                    "id": "44444444-4444-4444-8444-444444444444",
                    "status": "proposed",
                }
                self._s.suggestions.append(row)
                return MagicMock(data=[row])
            if self._update is not None:
                for r in self._s.suggestions:
                    r.update(self._update)
                return MagicMock(data=[])
            return MagicMock(data=self._s.suggestions[0] if self._s.suggestions else None)
        return super().execute()


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Generator[Store, None, None]:
    fake = Store()
    sc = MagicMock()
    sc.client = MagicMock()
    sc.client.table.side_effect = lambda name: Query(fake, name)

    def rpc(name: str, params: dict[str, Any] | None = None) -> MagicMock:
        params = params or {}
        if name == "ai_assist_add_text_spend":
            if not fake.text_spend:
                fake.text_spend.append({"month_key": params["p_month_key"], "total_usd_micros": 0})
            row = fake.text_spend[0]
            row["total_usd_micros"] = int(row.get("total_usd_micros") or 0) + params["p_micros"]
            if row["total_usd_micros"] >= params["p_cap"] and not row.get("killed_at"):
                row["killed_at"] = "2026-12-06T00:00:00+00:00"
            return MagicMock(execute=lambda: MagicMock(data=[row]))
        if name == "ai_assist_reset_text_kill":
            had = bool(fake.text_spend and fake.text_spend[0].get("killed_at"))
            if had:
                fake.text_spend[0]["admin_reset_at"] = "2026-12-06T12:00:00+00:00"
            return MagicMock(execute=lambda: MagicMock(data=had))
        return MagicMock(
            execute=lambda: MagicMock(
                data=[{"allowed": fake.rate_allowed, "retry_after_seconds": 5, "current_count": 1}]
            )
        )

    sc.client.rpc.side_effect = rpc
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: sc)
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: sc)
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt", lambda t, s: {"sub": USER_ID, "exp": 9_999_999_999}
    )
    from app.services.admin_category_ai.guard import clear_admin_ai_config_cache

    clear_admin_ai_config_cache()
    yield fake
    clear_admin_ai_config_cache()


def _roles(monkeypatch: pytest.MonkeyPatch, *roles: str) -> None:
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda user_id, service_client: frozenset(roles)
    )


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _llm(
    monkeypatch: pytest.MonkeyPatch, parsed: dict[str, Any] | None = None, sources: Any = None
) -> AsyncMock:
    mock = AsyncMock(return_value=(parsed or GOOD, "openai/gpt-4o-mini", 1000, sources or []))
    monkeypatch.setattr("app.services.admin_category_ai.clients.call_openrouter_chat", mock)
    return mock


BODY = {"kind": "product", "name": "Water bottle 20L"}


def test_output_never_contains_prices() -> None:
    out = prompts.sanitize_output(GOOD)
    assert "K50" not in out["description"] and "Costs" not in out["description"]
    assert "Great for camping." in out["description"]
    assert "Price" not in out["spec"] and out["spec"]["Capacity"] == "20L"
    assert [g["name"] for g in out["variant_groups"]] == ["Colour"]
    assert out["variant_groups"][0]["values"] == ["Blue", "Red"]


def test_vendor_suggest_is_proposal_only_and_costs_text_budget(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _llm(monkeypatch)
    res = client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["review_required"] is True and data["sources"] == []
    assert (
        store.suggestions[0]["status"] == "proposed" and store.suggestions[0]["web_lookup"] is False
    )
    assert store.text_spend and store.text_spend[0]["total_usd_micros"] > 0
    assert store.spend == []  # image budget untouched
    assert store.cost_log[0]["kind"] == "text"


def test_flag_off_blocks_vendor(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    store.feature_flags[0]["enabled"] = False
    res = client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY)
    assert res.status_code == 404
    llm.assert_not_called()


def test_text_monthly_cap_blocks_call(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    from app.services.admin_category_ai.guard import current_month_key

    store.text_spend.append(
        {
            "month_key": current_month_key(),
            "total_usd_micros": 10_000_000,
            "killed_at": "2026-12-06T00:00:00+00:00",
        }
    )
    res = client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY)
    assert res.status_code == 503
    llm.assert_not_called()


def test_image_kill_switch_does_not_block_text(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _llm(monkeypatch)
    from app.services.admin_category_ai.guard import current_month_key

    store.spend.append(
        {
            "month_key": current_month_key(),
            "total_usd_micros": 3_000_000,
            "killed_at": "2026-12-06T00:00:00+00:00",
        }
    )
    assert client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY).status_code == 200


def test_spend_crossing_cap_trips_text_kill_switch(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _llm(monkeypatch)
    from app.services.admin_category_ai.guard import current_month_key

    store.text_spend.append({"month_key": current_month_key(), "total_usd_micros": 9_999_999})
    assert client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY).status_code == 200
    assert store.text_spend[0]["killed_at"]
    assert client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY).status_code == 503


def test_vendor_daily_quota_blocks(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    store.rate_allowed = False
    res = client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY)
    assert res.status_code == 429
    llm.assert_not_called()


def test_provider_error_logs_failure_and_charges_nothing(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    monkeypatch.setattr(
        "app.services.admin_category_ai.clients.call_openrouter_chat",
        AsyncMock(side_effect=RuntimeError("boom")),
    )
    res = client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY)
    assert res.status_code == 502
    assert (
        store.cost_log[0]["outcome"] == "failure" and not store.text_spend and not store.suggestions
    )


def test_vendor_cannot_request_web_lookup(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    res = client.post("/vendor/ai-assist/suggest", headers=AUTH, json={**BODY, "web_lookup": True})
    assert res.status_code == 422  # field not accepted on the vendor surface
    llm.assert_not_called()


def test_non_admin_cannot_use_admin_endpoint(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    res = client.post("/admin/ai-assist/suggest", headers=AUTH, json={**BODY, "web_lookup": True})
    assert res.status_code in (401, 403)
    llm.assert_not_called()


def test_admin_web_lookup_stores_http_sources_only(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "admin")
    llm = _llm(monkeypatch, sources=[{"url": "https://example.com/spec", "title": "Spec"}])
    res = client.post("/admin/ai-assist/suggest", headers=AUTH, json={**BODY, "web_lookup": True})
    assert res.status_code == 200, res.text
    assert res.json()["sources"] == [{"url": "https://example.com/spec", "title": "Spec"}]
    assert store.suggestions[0]["web_lookup"] is True
    assert store.suggestions[0]["sources"][0]["url"] == "https://example.com/spec"
    assert llm.call_args.kwargs["model"].endswith(":online")
    assert store.cost_log[0]["est_cost_usd_micros"] >= 30_000  # flat web fee included


def test_citations_filter_non_http() -> None:
    from app.services.admin_category_ai.clients import _citations

    msg = {
        "annotations": [
            {"url_citation": {"url": "javascript:alert(1)", "title": "x"}},
            {"url_citation": {"url": "https://a.test/x", "title": "A"}},
            {"url_citation": {"url": "https://a.test/x", "title": "dup"}},
        ]
    }
    assert _citations(msg) == [{"url": "https://a.test/x", "title": "A"}]


def test_decision_recorded_once_and_only_by_requester(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    _llm(monkeypatch)
    sid = client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY).json()["suggestion_id"]
    url = f"/vendor/ai-assist/suggestions/{sid}/decision"
    assert client.post(url, headers=AUTH, json={"decision": "accepted"}).status_code == 200
    assert store.suggestions[0]["status"] == "accepted"
    assert client.post(url, headers=AUTH, json={"decision": "rejected"}).status_code == 409
    store.suggestions[0]["actor_id"] = "someone-else"
    store.suggestions[0]["status"] = "proposed"
    assert client.post(url, headers=AUTH, json={"decision": "accepted"}).status_code == 404


def test_catalog_options_known_specs_no_prices_no_ai_call(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.listings.variants import ListingVariantSet, OptionGroup, OptionValue

    def group(labels: list[str]) -> OptionGroup:
        return OptionGroup(
            id="g", name="Storage", values=tuple(OptionValue(id=x, label=x) for x in labels)
        )

    monkeypatch.setattr(
        "app.routers.vendor_ai_assist.load_variant_sets",
        lambda _c, _ids: {
            "l1": ListingVariantSet(listing_id="l1", groups=(group(["64GB", "128GB"]),)),
            "l2": ListingVariantSet(listing_id="l2", groups=(group(["128GB"]),)),
        },
    )
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    res = client.get(f"/vendor/ai-assist/catalog/{PRODUCT_ID}/options", headers=AUTH)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["spec"] == {"RAM": "4GB"}
    assert data["variant_groups"] == [{"name": "Storage", "values": ["128GB", "64GB"]}]
    assert "price" not in str(data).lower()
    llm.assert_not_called()
    store.feature_flags[0]["enabled"] = False
    assert (
        client.get(f"/vendor/ai-assist/catalog/{PRODUCT_ID}/options", headers=AUTH).status_code
        == 404
    )


def test_bad_json_reply_still_records_spend(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.admin_category_ai.clients import OpenRouterBadReply

    _roles(monkeypatch, "vendor")
    monkeypatch.setattr(
        "app.services.admin_category_ai.clients.call_openrouter_chat",
        AsyncMock(side_effect=OpenRouterBadReply("non-JSON", tokens=2000, model="m")),
    )
    assert client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY).status_code == 502
    assert store.text_spend[0]["total_usd_micros"] > 0
    assert not store.suggestions


def test_web_lookup_without_sources_is_refused_and_not_stored(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "admin")
    _llm(monkeypatch, sources=[])
    res = client.post("/admin/ai-assist/suggest", headers=AUTH, json={**BODY, "web_lookup": True})
    assert res.status_code == 422
    assert not store.suggestions
    assert store.text_spend[0]["total_usd_micros"] > 0  # the call was paid for


def test_zk_prices_are_scrubbed() -> None:
    out = prompts.sanitize_output(
        {
            "description": "Nice phone. Sells for ZK500 today. Has 4GB RAM.",
            "spec": {"Note": "ZK 500"},
        }
    )
    assert "ZK" not in out["description"] and out["spec"] == {}
    assert "4GB RAM." in out["description"]


def test_combined_cap_blocks_text_when_ask_spend_is_high(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    llm = _llm(monkeypatch)
    monkeypatch.setattr(
        "app.services.ask.spend.current_month_total_usd_micros", lambda **_k: 15_000_000
    )
    assert client.post("/vendor/ai-assist/suggest", headers=AUTH, json=BODY).status_code == 503
    llm.assert_not_called()


def test_image_quota_counts_images_not_requests(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.admin_category_ai import guard

    seen: dict[str, Any] = {}

    def fake_bump(**kw: Any) -> tuple[bool, int]:
        seen.update(kw)
        return True, 0

    monkeypatch.setattr(guard, "bump_rate_counter", fake_bump)
    sc = MagicMock()
    sc.table.side_effect = lambda name: Query(store, name)
    guard.consume_daily_quota(client=sc, kind="image", units_per_request=1)
    assert seen["limit"] == 5  # 5 images, 1 per request -> 5 requests a day


def test_reset_text_kill_is_admin_only_and_audited(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.text_spend.append(
        {"month_key": "2026-12", "total_usd_micros": 10_000_000, "killed_at": "x"}
    )
    _roles(monkeypatch, "vendor")
    assert client.post("/admin/ai-assist/reset-text-kill", headers=AUTH).status_code in (401, 403)
    _roles(monkeypatch, "admin")
    res = client.post("/admin/ai-assist/reset-text-kill", headers=AUTH)
    assert res.status_code == 200, res.text
    assert res.json()["reset"] is True
    assert store.text_spend[0]["admin_reset_at"]
    assert store.audit[-1]["action"] == "ai_assist.text_kill.reset"
