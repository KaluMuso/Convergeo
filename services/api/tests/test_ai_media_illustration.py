"""ai_illustration: flag off, extra image only, never slot 1, labelled by id, quotas, failures."""

# ruff: noqa: F811
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from app.errors import AppError
from app.services.admin_category_ai import clients, cost_log
from app.services.ai_media import flags, illustration
from app.services.ai_media.marker import is_illustration
from fastapi.testclient import TestClient
from tests.test_listing_ai_assist import (  # noqa: F401  (fixtures)
    AUTH,
    Query,
    Store,
    _roles,
    client,
    store,
)

VENDOR = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
LISTING = "33333333-3333-4333-8333-333333333333"
SUGGESTION = "44444444-4444-4444-8444-444444444444"
ACTOR = "actor-1"
SPEND = MagicMock()
REAL = f"listings/{VENDOR}/photo1"
ILLUS = f"listings/{VENDOR}/illustration/ai_s_0"


class FakeQuery:
    def __init__(self, db: FakeDb, name: str) -> None:
        self.db, self.name = db, name
        self.filters: list[tuple[str, Any]] = []
        self.single = False
        self.payload: dict[str, Any] | None = None
        self.mode = "select"

    def select(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def eq(self, key: str, value: Any) -> FakeQuery:
        self.filters.append((key, value))
        return self

    def order(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def maybe_single(self) -> FakeQuery:
        self.single = True
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self.mode, self.payload = "insert", payload
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self.mode, self.payload = "update", payload
        return self

    def execute(self) -> MagicMock:
        rows = self.db.tables.setdefault(self.name, [])
        if self.mode == "insert":
            row = {"id": SUGGESTION, **(self.payload or {})}
            if self.name == "ai_assist_suggestions":
                row["status"] = "proposed"
            rows.append(row)
            self.db.inserts.append((self.name, row))
            return MagicMock(data=[row])
        matched = [r for r in rows if all(r.get(k) == v for k, v in self.filters)]
        if self.mode == "update":
            for r in matched:
                r.update(self.payload or {})
            return MagicMock(data=matched)
        if self.single:
            return MagicMock(data=matched[0] if matched else None)
        return MagicMock(data=matched)


class FakeDb:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "vendor_listings": [{"id": LISTING, "vendor_id": VENDOR}],
            "listing_images": [
                {"id": "i1", "listing_id": LISTING, "position": 1, "cloudinary_public_id": REAL}
            ],
            "ai_assist_suggestions": [],
        }
        self.inserts: list[tuple[str, dict[str, Any]]] = []

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> FakeDb:
    fake = FakeDb()
    monkeypatch.setattr(flags, "assert_feature_on", lambda *_a, **_k: None)
    monkeypatch.setattr(illustration, "raise_if_monthly_killed", lambda *_a, **_k: None)
    monkeypatch.setattr(illustration, "consume_daily_quota", lambda **_k: None)
    monkeypatch.setattr(illustration, "_vendor_quota", lambda *_a, **_k: None)
    monkeypatch.setattr(illustration, "estimate_cost_micros", lambda **_k: 40_000)
    monkeypatch.setattr(illustration, "record_admin_ai_spend", SPEND)
    SPEND.reset_mock()
    monkeypatch.setattr(cost_log, "write_cost_log", MagicMock())
    monkeypatch.setattr(illustration, "resolve_effective_plan", lambda *_a, **_k: None)
    return fake


def _gen(monkeypatch: pytest.MonkeyPatch, **kw: Any) -> AsyncMock:
    mock = (
        AsyncMock(**kw)
        if kw
        else AsyncMock(return_value=[{"public_id": ILLUS, "session_id": "s", "option_index": "0"}])
    )
    monkeypatch.setattr(clients, "generate_image_options", mock)
    return mock


async def _run(db: FakeDb, name: str = "Blue water bottle") -> dict[str, Any]:
    return await illustration.run_illustration(
        db, actor_id=ACTOR, vendor_id=VENDOR, listing_id=LISTING, name=name, folder_prefix=None
    )


def test_is_illustration_only_matches_the_folder_segment() -> None:
    assert is_illustration(ILLUS)
    assert not is_illustration(REAL)
    assert not is_illustration(f"listings/{VENDOR}/my-illustration-photo")


@pytest.mark.parametrize(
    "bad", ["K50 bottle", "x", "call 0977123456 now", "shop@x.com", "see http://a.b"]
)
def test_clean_name_refuses_prices_contacts_links(bad: str) -> None:
    with pytest.raises(AppError) as err:
        illustration.clean_name(bad)
    assert err.value.http_status == 422


@pytest.mark.anyio
async def test_generates_a_proposal_and_leaves_the_listing_alone(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _gen(monkeypatch)
    out = await _run(db)
    assert out["public_id"] == ILLUS and out["suggestion_id"] == SUGGESTION
    # candidate only: no listing_images write, and the prompt carries only the cleaned name
    assert [t for t, _ in db.inserts] == ["ai_assist_suggestions"]
    assert gen.await_args is not None
    prompt = gen.await_args.kwargs["prompt"]
    assert "Blue water bottle" in prompt
    assert gen.await_args.kwargs["public_id_folder"].endswith("/illustration")
    assert db.tables["ai_assist_suggestions"][0]["output"]["feature"] == "illustration"


@pytest.mark.anyio
async def test_refused_without_a_real_first_photo(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _gen(monkeypatch)
    db.tables["listing_images"] = []
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.code == "ai_media.needs_real_photo"
    db.tables["listing_images"] = [
        {"id": "i1", "listing_id": LISTING, "position": 1, "cloudinary_public_id": ILLUS}
    ]
    with pytest.raises(AppError):
        await _run(db)
    gen.assert_not_called()


@pytest.mark.anyio
async def test_refused_when_gallery_full(db: FakeDb, monkeypatch: pytest.MonkeyPatch) -> None:
    gen = _gen(monkeypatch)
    db.tables["listing_images"] = [
        {"id": f"i{n}", "listing_id": LISTING, "position": n, "cloudinary_public_id": REAL}
        for n in range(1, 9)
    ]
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.code == "ai_media.gallery_full"
    gen.assert_not_called()


@pytest.mark.anyio
async def test_another_shops_listing_is_a_404(db: FakeDb, monkeypatch: pytest.MonkeyPatch) -> None:
    gen = _gen(monkeypatch)
    db.tables["vendor_listings"] = [{"id": LISTING, "vendor_id": OTHER}]
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.http_status == 404
    gen.assert_not_called()


@pytest.mark.anyio
async def test_quota_exhausted_stops_before_the_provider(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _gen(monkeypatch)

    def capped(**_k: Any) -> None:
        raise AppError(code="admin_ai.daily_cap", message="cap", http_status=429)

    monkeypatch.setattr(illustration, "consume_daily_quota", capped)
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.http_status == 429
    gen.assert_not_called()


@pytest.mark.anyio
async def test_budget_kill_switch_stops_it(db: FakeDb, monkeypatch: pytest.MonkeyPatch) -> None:
    gen = _gen(monkeypatch)

    def killed(*_a: Any, **_k: Any) -> None:
        raise AppError(code="admin_ai.monthly_cap", message="cap", http_status=429)

    monkeypatch.setattr(illustration, "raise_if_monthly_killed", killed)
    with pytest.raises(AppError):
        await _run(db)
    gen.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError("boom"),
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("reset"),
        httpx.HTTPStatusError(
            "bad gateway", request=httpx.Request("POST", "https://x"), response=httpx.Response(502)
        ),
    ],
)
async def test_unknown_provider_failures_still_count_the_estimate(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    _gen(monkeypatch, side_effect=failure)
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.code == "ai_media.failed"
    SPEND.assert_called_once()
    assert db.tables["ai_assist_suggestions"] == []


@pytest.mark.anyio
async def test_a_200_without_a_public_id_still_counts_the_estimate(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gen(monkeypatch, return_value=[{"session_id": "s", "option_index": "0"}])
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.code == "ai_media.failed"
    SPEND.assert_called_once()
    assert db.tables["ai_assist_suggestions"] == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError("CLOUDINARY_URL is not configured"),
        httpx.HTTPStatusError(
            "bad request", request=httpx.Request("POST", "https://x"), response=httpx.Response(400)
        ),
    ],
)
async def test_a_refusal_that_cannot_have_billed_costs_nothing(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    _gen(monkeypatch, side_effect=failure)
    with pytest.raises(AppError):
        await _run(db)
    SPEND.assert_not_called()


@pytest.mark.anyio
async def test_archived_listing_is_refused_before_any_spend(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _gen(monkeypatch)
    db.tables["vendor_listings"][0]["status"] = "archived"
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.code == "listing_not_editable"
    gen.assert_not_awaited()


@pytest.mark.anyio
async def test_plan_photo_cap_stops_generation(db: FakeDb, monkeypatch: pytest.MonkeyPatch) -> None:
    gen = _gen(monkeypatch)
    plan = MagicMock(max_images_per_listing=1)
    monkeypatch.setattr(illustration, "resolve_effective_plan", lambda *_a, **_k: plan)
    with pytest.raises(AppError) as err:
        await _run(db)
    assert err.value.code == "ai_media.gallery_full"
    gen.assert_not_awaited()


def test_accept_refused_on_an_archived_listing(db: FakeDb) -> None:
    _proposed(db)
    db.tables["vendor_listings"][0]["status"] = "archived"
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.code == "listing_not_editable"
    assert db.inserts == []


def test_accept_refused_over_the_plan_photo_cap(
    db: FakeDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    _proposed(db)
    plan = MagicMock(max_images_per_listing=1)
    monkeypatch.setattr(illustration, "resolve_effective_plan", lambda *_a, **_k: plan)
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.code == "ai_media.gallery_full"
    assert db.inserts == []


def _proposed(db: FakeDb, **over: Any) -> None:
    db.tables["ai_assist_suggestions"] = [
        {
            "id": SUGGESTION,
            "actor_id": ACTOR,
            "status": "proposed",
            "output": {"feature": "illustration", "listing_id": LISTING, "public_id": ILLUS},
            **over,
        }
    ]


def _accept(db: FakeDb) -> dict[str, Any]:
    return illustration.accept_illustration(
        db, actor_id=ACTOR, vendor_id=VENDOR, suggestion_id=SUGGESTION
    )


def test_accept_adds_slot_two_and_writes_the_audit_decision(db: FakeDb) -> None:
    _proposed(db)
    out = _accept(db)
    assert out["position"] == 2
    added = [r for t, r in db.inserts if t == "listing_images"][0]
    assert added["cloudinary_public_id"] == ILLUS and added["position"] == 2
    assert db.tables["ai_assist_suggestions"][0]["status"] == "accepted"
    assert db.tables["ai_assist_suggestions"][0]["decided_at"]


def test_accept_picks_the_first_free_slot_after_one(db: FakeDb) -> None:
    _proposed(db)
    db.tables["listing_images"] += [
        {"id": "i2", "listing_id": LISTING, "position": 2, "cloudinary_public_id": REAL},
        {"id": "i4", "listing_id": LISTING, "position": 4, "cloudinary_public_id": REAL},
    ]
    assert _accept(db)["position"] == 3


def test_accept_twice_is_refused(db: FakeDb) -> None:
    _proposed(db, status="accepted")
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.http_status == 409


def test_only_the_requester_can_accept(db: FakeDb) -> None:
    _proposed(db, actor_id="someone-else")
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.http_status == 404


def test_accept_refuses_a_non_illustration_suggestion(db: FakeDb) -> None:
    _proposed(db, output={"feature": "photo_listing", "name": "x"})
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.http_status == 404


def test_accept_refuses_a_tampered_real_photo_id(db: FakeDb) -> None:
    """A suggestion row can never be used to slot a plain upload in as an 'illustration'."""
    _proposed(db, output={"feature": "illustration", "listing_id": LISTING, "public_id": REAL})
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.http_status == 404
    assert not [t for t, _ in db.inserts if t == "listing_images"]


def test_accept_refused_when_the_real_photo_was_deleted(db: FakeDb) -> None:
    _proposed(db)
    db.tables["listing_images"] = []
    with pytest.raises(AppError) as err:
        _accept(db)
    assert err.value.code == "ai_media.needs_real_photo"


def test_routes_are_404_with_the_flag_off(
    client: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    _roles(monkeypatch, "vendor")
    gen = _gen(monkeypatch)
    body = {"listing_id": LISTING, "name": "Blue water bottle"}
    assert client.post("/vendor/ai-media/illustration", headers=AUTH, json=body).status_code == 404
    assert (
        client.post(f"/vendor/ai-media/illustration/{SUGGESTION}/accept", headers=AUTH).status_code
        == 404
    )
    gen.assert_not_called()
