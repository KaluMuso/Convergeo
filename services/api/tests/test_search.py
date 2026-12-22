from __future__ import annotations

from collections.abc import Generator
from typing import Any
from uuid import UUID

import pytest
from app.main import create_app
from app.services.search import SearchHit, attach_route_slugs, call_search_rrf
from fastapi import FastAPI
from fastapi.testclient import TestClient

ITEL_ID = UUID("00000000-0000-4000-8000-000000000133")
CHITENGE_ID = UUID("00000000-0000-4000-8000-000000000136")
DRESS_ID = UUID("00000000-0000-4000-8000-000000000039")
KITCHEN_ID = UUID("00000000-0000-4000-8000-000000000073")


def _hit(
    *,
    entity_id: UUID,
    title: str,
    entity_kind: str = "product",
    category_path: str | None = None,
    price_min_ngwee: int | None = None,
    price_max_ngwee: int | None = None,
    locale_terms: list[str] | None = None,
    score: float = 0.9,
) -> dict[str, Any]:
    return {
        "id": str(UUID(int=entity_id.int % (2**128 - 1))),
        "entity_kind": entity_kind,
        "entity_id": str(entity_id),
        "title": title,
        "body": None,
        "category_path": category_path,
        "price_min_ngwee": price_min_ngwee,
        "price_max_ngwee": price_max_ngwee,
        "lat": None,
        "lng": None,
        "locale_terms": locale_terms,
        "boost_signals": {},
        "rrf_score": score,
    }


ITEL_HIT = _hit(
    entity_id=ITEL_ID,
    title="Itel A70 Smartphone",
    category_path="electronics/phones",
    price_min_ngwee=450000,
    price_max_ngwee=450000,
    score=1.2,
)
CHITENGE_HIT = _hit(
    entity_id=CHITENGE_ID,
    title="6-Yard Chitenge Print",
    category_path="fashion-beauty/chitenge-fabric",
    price_min_ngwee=15000,
    price_max_ngwee=15000,
    locale_terms=["chitenge", "chitange"],
    score=1.0,
)
DRESS_HIT = _hit(
    entity_id=DRESS_ID,
    title="Women's Clothing Standard",
    category_path="fashion-beauty/womens-clothing",
    price_min_ngwee=25000,
    price_max_ngwee=25000,
    locale_terms=["dress", "nguwafwila"],
    score=0.95,
)
KITCHEN_HIT = _hit(
    entity_id=KITCHEN_ID,
    title="Kitchenware Standard",
    category_path="home-living/kitchenware",
    price_min_ngwee=9000,
    price_max_ngwee=9000,
    locale_terms=["kitchenware", "pots", "pans"],
    score=0.7,
)
SERVICE_HIT = _hit(
    entity_id=UUID("00000000-0000-4000-8000-000000001001"),
    title="Lusaka Plumbing Services",
    entity_kind="service",
    category_path="home-living/plumbing",
    score=0.85,
)
EVENT_HIT = _hit(
    entity_id=UUID("00000000-0000-4000-8000-000000002001"),
    title="Lusaka Music Festival",
    entity_kind="event",
    category_path="events/music",
    score=0.8,
)
VENDOR_HIT = _hit(
    entity_id=UUID("00000000-0000-4000-8000-000000003001"),
    title="Lusaka Electronics Hub",
    entity_kind="vendor",
    category_path="electronics/phones",
    score=0.75,
)


def _matches_entity_scope(row: dict[str, Any], filters: dict[str, Any]) -> bool:
    entity_kinds = filters.get("entity_kinds")
    if isinstance(entity_kinds, list):
        return row["entity_kind"] in entity_kinds
    entity_kind = filters.get("entity_kind")
    if entity_kind is not None:
        return bool(row["entity_kind"] == entity_kind)
    return True


class FakeRpcResponse:
    def __init__(self, data: list[Any]) -> None:
        self.data = data


class FakeRpc:
    def __init__(self, name: str, params: dict[str, Any], handler: Any) -> None:
        self.name = name
        self.params = params
        self._handler = handler

    def execute(self) -> FakeRpcResponse:
        return FakeRpcResponse(self._handler(self.name, self.params))


class _EmptyTableQuery:
    """No-op table stub so ``attach_route_slugs`` can run against RPC-only fakes."""

    def select(self, *_a: Any, **_k: Any) -> _EmptyTableQuery:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _EmptyTableQuery:
        return self

    def eq(self, *_a: Any, **_k: Any) -> _EmptyTableQuery:
        return self

    def execute(self) -> FakeRpcResponse:
        return FakeRpcResponse([])


class FakeSupabaseClient:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def rpc(self, name: str, params: dict[str, Any]) -> FakeRpc:
        self.calls.append((name, params))
        return FakeRpc(name, params, self._handler)

    def table(self, _name: str) -> _EmptyTableQuery:
        return _EmptyTableQuery()


def _default_rpc_handler(name: str, params: dict[str, Any]) -> list[Any]:
    if name == "expand_search_terms":
        query = str(params.get("p_query", ""))
        if query.lower() == "chitange":
            return [f"{query} chitenge"]
        return [query]

    if name != "search_rrf" and name != "search_query_facets":
        return []

    query = str(params.get("query", "")).lower()
    filters = params.get("filters") or {}
    category_path = filters.get("category_path")
    price_min = filters.get("price_min_ngwee")
    price_max = filters.get("price_max_ngwee")

    candidates: list[dict[str, Any]] = []
    if "itel" in query:
        candidates.append(ITEL_HIT)
    if "chitange" in query or "chitenge" in query:
        candidates.append(CHITENGE_HIT)
    if "dress" in query or "kitchen" in query or "party" in query:
        candidates.extend([DRESS_HIT, KITCHEN_HIT])
    if "plumb" in query:
        candidates.append(SERVICE_HIT)
    if "festival" in query or "music" in query:
        candidates.append(EVENT_HIT)
    if "electronics hub" in query or "vendor shop" in query:
        candidates.append(VENDOR_HIT)

    if not candidates and query:
        candidates = [ITEL_HIT, CHITENGE_HIT, DRESS_HIT]

    if name == "search_query_facets":
        category_counts: dict[str, int] = {}
        price_counts = {
            "under_50k": 0,
            "50k_200k": 0,
            "200k_500k": 0,
            "over_500k": 0,
        }
        for row in candidates:
            if not _matches_entity_scope(row, filters):
                continue
            row_path = row.get("category_path")
            row_max = row.get("price_max_ngwee")
            if price_min is not None and row_max is not None and row_max < price_min:
                continue
            if price_max is not None:
                row_min = row.get("price_min_ngwee")
                if row_min is not None and row_min > price_max:
                    continue
            if isinstance(row_path, str) and row_path:
                category_counts[row_path] = category_counts.get(row_path, 0) + 1

        for row in candidates:
            if not _matches_entity_scope(row, filters):
                continue
            row_path = row.get("category_path")
            if category_path is not None and (
                not isinstance(row_path, str) or not row_path.startswith(str(category_path))
            ):
                continue
            price = row.get("price_min_ngwee") or 0
            if row["entity_kind"] not in ("product", "listing"):
                continue
            if price < 50_000:
                bucket = "under_50k"
            elif price < 200_000:
                bucket = "50k_200k"
            elif price < 500_000:
                bucket = "200k_500k"
            else:
                bucket = "over_500k"
            price_counts[bucket] += 1

        return [
            {
                "categories": [
                    {"value": value, "count": count}
                    for value, count in sorted(category_counts.items())
                ],
                "price": [
                    {"value": value, "count": price_counts[value]}
                    for value in ("under_50k", "50k_200k", "200k_500k", "over_500k")
                ],
            }
        ]

    filtered: list[dict[str, Any]] = []
    for row in candidates:
        if not _matches_entity_scope(row, filters):
            continue
        row_path = row.get("category_path")
        if category_path is not None and (
            not isinstance(row_path, str) or not row_path.startswith(str(category_path))
        ):
            continue
        row_max = row.get("price_max_ngwee")
        if price_min is not None and row_max is not None and row_max < price_min:
            continue
        row_min = row.get("price_min_ngwee")
        if price_max is not None and row_min is not None and row_min > price_max:
            continue
        filtered.append(row)

    return filtered


@pytest.fixture
def fake_supabase() -> FakeSupabaseClient:
    return FakeSupabaseClient(_default_rpc_handler)


@pytest.fixture
def search_client(
    fake_supabase: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    from app.deps import get_supabase_client

    class FakeServiceClient:
        def __init__(self, client: FakeSupabaseClient) -> None:
            self.client = client

    def override() -> FakeServiceClient:
        return FakeServiceClient(fake_supabase)

    monkeypatch.setattr(
        "app.services.search.fetch_query_embedding",
        _semantic_embedding_fetcher,
    )
    app: FastAPI = create_app()
    app.dependency_overrides[get_supabase_client] = override
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


async def _semantic_embedding_fetcher(query: str) -> list[float] | None:
    if "dress" in query.lower() and "kitchen" in query.lower():
        return [0.1] * 384
    return None


async def _failing_embedding_fetcher(_query: str) -> list[float] | None:
    raise RuntimeError("embedding service unavailable")


def test_exact_query_returns_itel_a70(search_client: TestClient) -> None:
    response = search_client.get("/search", params={"q": "itel A70"})
    assert response.status_code == 200
    body = response.json()
    titles = [item["title"] for item in body["results"]]
    assert any("Itel A70" in title for title in titles)
    assert body["total"] >= 1


def test_short_query_with_only_unrelated_neighbours_returns_no_results(
    search_client: TestClient,
) -> None:
    """The fake RPC returns three unrelated catalogue hits for an unknown short
    query (as the vector lane would); none is a lexical match for "t-shirt"."""
    response = search_client.get("/search", params={"q": "t-shirt"})
    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["total"] == 0


def test_fuzzy_query_chitange_returns_chitenge(search_client: TestClient) -> None:
    response = search_client.get("/search", params={"q": "chitange"})
    assert response.status_code == 200
    body = response.json()
    assert "chitenge" in body["expanded_query"].lower()
    titles = [item["title"].lower() for item in body["results"]]
    assert any("chitenge" in title for title in titles)


def test_semantic_query_returns_dress_results(search_client: TestClient) -> None:
    response = search_client.get("/search", params={"q": "dress for kitchen party"})
    assert response.status_code == 200
    body = response.json()
    titles = [item["title"].lower() for item in body["results"]]
    assert any("women" in title or "dress" in title for title in titles)
    assert body["degraded"] is False


def test_embedding_failure_degrades_without_500(
    fake_supabase: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.deps import get_supabase_client

    class FakeServiceClient:
        def __init__(self, client: FakeSupabaseClient) -> None:
            self.client = client

    monkeypatch.setattr(
        "app.services.search.fetch_query_embedding",
        _failing_embedding_fetcher,
    )
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: FakeServiceClient(fake_supabase)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/search", params={"q": "itel A70"})
        assert response.status_code == 200
        body = response.json()
        assert body["degraded"] is True
        assert body["total"] >= 1
    app.dependency_overrides.clear()


def test_facet_filters_compose(search_client: TestClient) -> None:
    response = search_client.get(
        "/search",
        params={
            "q": "itel",
            "kind": "products",
            "category_path": "electronics",
            "price_min_ngwee": 400000,
            "price_max_ngwee": 500000,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["results"][0]["title"] == "Itel A70 Smartphone"


def test_search_returns_sql_facets(search_client: TestClient) -> None:
    response = search_client.get("/search", params={"q": "itel"})
    assert response.status_code == 200
    body = response.json()
    assert body["facets"] is not None
    categories = {item["value"]: item["count"] for item in body["facets"]["categories"]}
    assert categories.get("electronics/phones", 0) >= 1


def test_search_returns_service_tab_facets(search_client: TestClient) -> None:
    response = search_client.get("/search", params={"q": "plumbing", "kind": "services"})
    assert response.status_code == 200
    body = response.json()
    assert body["facets"] is not None
    categories = {item["value"]: item["count"] for item in body["facets"]["categories"]}
    assert categories.get("home-living/plumbing", 0) >= 1
    assert all(bucket["count"] == 0 for bucket in body["facets"]["price"])


def test_search_returns_vendor_tab_facets(search_client: TestClient) -> None:
    response = search_client.get("/search", params={"q": "electronics hub", "kind": "vendors"})
    assert response.status_code == 200
    body = response.json()
    assert body["facets"] is not None
    categories = {item["value"]: item["count"] for item in body["facets"]["categories"]}
    assert categories.get("electronics/phones", 0) >= 1
    assert all(bucket["count"] == 0 for bucket in body["facets"]["price"])


def test_injection_safe_tsquery_string(search_client: TestClient) -> None:
    malicious = 'foo & bar | baz !"()'
    response = search_client.get("/search", params={"q": malicious})
    assert response.status_code == 200
    body = response.json()
    assert "results" in body
    assert body["total"] >= 0


def test_suggest_returns_prefix_matches(search_client: TestClient) -> None:
    response = search_client.get("/search/suggest", params={"q": "itel"})
    assert response.status_code == 200
    body = response.json()
    assert body["suggestions"]
    assert all(item["title"].lower().startswith("itel") for item in body["suggestions"])


def test_suggest_includes_route_slugs(
    fake_supabase: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.search import run_suggest

    product_id = UUID("a0000133-0000-4000-8000-000000000001")

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        return [
            _hit(
                entity_id=product_id,
                title="Itel A70 Smartphone",
                entity_kind="product",
                price_min_ngwee=450000,
                price_max_ngwee=450000,
                score=1.0,
            ),
        ]

    class _SlugTableQuery(_EmptyTableQuery):
        def __init__(self, table: str) -> None:
            self._table = table
            self._ids: set[str] | None = None

        def select(self, *_a: Any, **_k: Any) -> _SlugTableQuery:
            return self

        def in_(self, _column: str, values: list[str]) -> _SlugTableQuery:
            self._ids = {str(value) for value in values}
            return self

        def eq(self, *_a: Any, **_k: Any) -> _SlugTableQuery:
            return self

        def execute(self) -> FakeRpcResponse:
            if self._table == "products":
                return FakeRpcResponse(
                    [{"id": str(product_id), "slug": "itel-a70"}]
                )
            return FakeRpcResponse([])

    class _Client(FakeSupabaseClient):
        def table(self, name: str) -> _SlugTableQuery:
            return _SlugTableQuery(name)

    suggestions = run_suggest(_Client(handler), query="itel").suggestions
    assert suggestions[0].slug == "itel-a70"


def test_search_rrf_uses_bound_parameters(fake_supabase: FakeSupabaseClient) -> None:
    hits = call_search_rrf(
        fake_supabase,
        query='foo & bar | baz',
        embedding=None,
        filters={"entity_kind": "product"},
    )
    assert isinstance(hits, list)
    rpc_calls = [call for call in fake_supabase.calls if call[0] == "search_rrf"]
    assert rpc_calls
    _, params = rpc_calls[-1]
    assert params["query"] == 'foo & bar | baz'
    assert "query_embedding" not in params


RETAIL_LISTING_ID = UUID("00000000-0000-4000-8000-0000000004a1")
WHOLESALE_LISTING_ID = UUID("00000000-0000-4000-8000-0000000004a2")


class _ListingTableQuery(_EmptyTableQuery):
    """Minimal PostgREST-ish stub for vendor_listings id/wholesale lookups."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._ids: set[str] | None = None
        self._wholesale_only = False
        self._status: str | None = None
        self._vendor_status: str | None = None
        self._parent_column: str | None = None

    def select(self, *_a: Any, **_k: Any) -> _ListingTableQuery:
        return self

    def in_(self, column: str, values: list[str]) -> _ListingTableQuery:
        self._ids = {str(value) for value in values}
        if column in {"product_id", "vendor_id"}:
            self._parent_column = column
        return self

    def eq(self, column: str, value: Any) -> _ListingTableQuery:
        if column == "wholesale":
            self._wholesale_only = bool(value)
        if column == "status":
            self._status = str(value)
        if column == "vendors.status":
            self._vendor_status = str(value)
        return self

    def execute(self) -> FakeRpcResponse:
        rows = self._rows
        if self._parent_column is not None and self._ids is not None:
            rows = [
                row
                for row in rows
                if str(row.get(self._parent_column)) in self._ids
            ]
        elif self._ids is not None:
            rows = [row for row in rows if str(row.get("id")) in self._ids]
        if self._wholesale_only:
            rows = [row for row in rows if row.get("wholesale")]
        if self._status is not None:
            rows = [row for row in rows if str(row.get("status", "active")) == self._status]
        if self._vendor_status is not None:
            filtered: list[dict[str, Any]] = []
            for row in rows:
                vendor = row.get("vendors")
                if isinstance(vendor, list):
                    vendor = vendor[0] if vendor else None
                if isinstance(vendor, dict) and str(vendor.get("status")) == self._vendor_status:
                    filtered.append(row)
            rows = filtered
        # Parent lookups (demo product/vendor probes) need id + parent columns.
        if self._parent_column is not None:
            return FakeRpcResponse(
                [
                    {
                        "id": row["id"],
                        self._parent_column: row.get(self._parent_column),
                    }
                    for row in rows
                    if row.get("id") is not None
                ]
            )
        return FakeRpcResponse([dict(row) for row in rows])


class _ImageTableQuery(_EmptyTableQuery):
    """Minimal stub for listing_images demo-marker lookups."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._ids: set[str] | None = None

    def select(self, *_a: Any, **_k: Any) -> _ImageTableQuery:
        return self

    def in_(self, _column: str, values: list[str]) -> _ImageTableQuery:
        self._ids = {str(value) for value in values}
        return self

    def execute(self) -> FakeRpcResponse:
        rows = self._rows
        if self._ids is not None:
            rows = [row for row in rows if str(row.get("listing_id")) in self._ids]
        return FakeRpcResponse(
            [
                {
                    "listing_id": row["listing_id"],
                    "cloudinary_public_id": row.get("cloudinary_public_id"),
                }
                for row in rows
            ]
        )


class FakeClientWithListings(FakeSupabaseClient):
    def __init__(
        self,
        handler: Any,
        listing_rows: list[dict[str, Any]],
        image_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(handler)
        self._listing_rows = listing_rows
        self._image_rows = image_rows or []

    def table(self, name: str) -> _EmptyTableQuery:
        if name == "listing_images":
            return _ImageTableQuery(self._image_rows)
        if name == "vendor_listings":
            return _ListingTableQuery(self._listing_rows)
        return _EmptyTableQuery()


async def _no_embedding(_query: str) -> list[float] | None:
    return None


def _charger_handler(name: str, params: dict[str, Any]) -> list[Any]:
    if name == "expand_search_terms":
        return [str(params.get("p_query", ""))]
    if name != "search_rrf":
        return []
    retail = _hit(
        entity_id=RETAIL_LISTING_ID,
        title="Single Phone Charger",
        entity_kind="listing",
    )
    wholesale = _hit(
        entity_id=WHOLESALE_LISTING_ID,
        title="Bulk Chargers — carton of 50",
        entity_kind="listing",
    )
    return [retail, wholesale]


def _charger_client() -> FakeClientWithListings:
    return FakeClientWithListings(
        _charger_handler,
        [
            {
                "id": str(RETAIL_LISTING_ID),
                "product_id": None,
                "title_override": "Single Phone Charger",
                "status": "active",
                "wholesale": False,
                "vendors": {"status": "active"},
            },
            {
                "id": str(WHOLESALE_LISTING_ID),
                "product_id": None,
                "title_override": "Bulk Chargers",
                "status": "active",
                "wholesale": True,
                "vendors": {"status": "active"},
            },
        ],
    )


def test_search_attaches_public_slugs_for_product_and_listing_hits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Search must emit route slugs — customer PDP looks up by slug, not UUID."""
    import asyncio

    from app.services.search import run_search

    product_id = UUID("a0000133-0000-4000-8000-000000000001")
    listing_id = UUID("1036bd7b-f861-9ea2-b97c-0ddbf22eb2ed")

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        return [
            _hit(
                entity_id=listing_id,
                title="Itel A70 Smartphone",
                entity_kind="listing",
                score=1.1,
            ),
            _hit(
                entity_id=product_id,
                title="Itel A70 Smartphone",
                entity_kind="product",
                price_min_ngwee=450000,
                price_max_ngwee=450000,
                score=1.0,
            ),
        ]

    class _SlugTableQuery(_EmptyTableQuery):
        def __init__(self, table: str) -> None:
            self._table = table
            self._ids: set[str] | None = None
            self._wholesale_only = False

        def select(self, *_a: Any, **_k: Any) -> _SlugTableQuery:
            return self

        def in_(self, _column: str, values: list[str]) -> _SlugTableQuery:
            self._ids = {str(value) for value in values}
            return self

        def eq(self, column: str, value: Any) -> _SlugTableQuery:
            if column == "wholesale":
                self._wholesale_only = bool(value)
            return self

        def execute(self) -> FakeRpcResponse:
            # Wholesale filter probe must not invent wholesale rows.
            if self._wholesale_only:
                return FakeRpcResponse([])
            ids = self._ids or set()
            if self._table == "products":
                rows: list[dict[str, Any]] = [
                    {"id": str(product_id), "slug": "itel-a70"}
                    for entity_id in ids
                    if entity_id == str(product_id)
                ]
                return FakeRpcResponse(rows)
            if self._table == "vendor_listings":
                rows = [
                    {
                        "id": str(listing_id),
                        "product_id": str(product_id),
                        "status": "active",
                        "vendors": {"status": "active"},
                        "products": {"slug": "itel-a70", "status": "active"},
                    }
                    for entity_id in ids
                    if entity_id == str(listing_id)
                ]
                return FakeRpcResponse(rows)
            return FakeRpcResponse([])

    class _Client(FakeSupabaseClient):
        def table(self, name: str) -> _SlugTableQuery:
            return _SlugTableQuery(name)

    monkeypatch.setattr("app.services.search.fetch_query_embedding", _no_embedding)
    result = asyncio.run(run_search(_Client(handler), query="itel"))
    # The live listing and the catalogue product are the same ream. Show the listing.
    assert [hit.entity_kind for hit in result.results] == ["listing"]
    assert result.results[0].slug == "itel-a70"
    assert result.results[0].entity_id == str(listing_id)


def test_search_keeps_catalog_card_when_no_live_listing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A catalogue product with no listing hit stays. A listing of another product does too."""
    import asyncio

    from app.services.search import run_search

    product_id = UUID("a0000133-0000-4000-8000-0000000000a4")
    other_listing_id = UUID("1036bd7b-f861-9ea2-b97c-0ddbf22eb2ee")

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        return [
            _hit(
                entity_id=product_id,
                title="A4 Copy Paper Ream",
                entity_kind="product",
                price_min_ngwee=8500,
                price_max_ngwee=8500,
                score=1.2,
            ),
            _hit(
                entity_id=other_listing_id,
                title="Other shop paper",
                entity_kind="listing",
                score=0.4,
            ),
        ]

    class _Query(_EmptyTableQuery):
        def __init__(self, table: str) -> None:
            self._table = table
            self._ids: set[str] | None = None
            self._wholesale_only = False

        def select(self, *_a: Any, **_k: Any) -> _Query:
            return self

        def in_(self, _column: str, values: list[str]) -> _Query:
            self._ids = {str(value) for value in values}
            return self

        def eq(self, column: str, value: Any) -> _Query:
            if column == "wholesale":
                self._wholesale_only = bool(value)
            return self

        def order(self, *_a: Any, **_k: Any) -> _Query:
            return self

        def execute(self) -> FakeRpcResponse:
            if self._wholesale_only:
                return FakeRpcResponse([])
            ids = self._ids or set()
            if self._table == "products":
                return FakeRpcResponse(
                    [{"id": str(product_id), "slug": "a4-copy-paper-ream"}]
                    if str(product_id) in ids
                    else []
                )
            if self._table == "vendor_listings":
                # Standalone listing: no product_id, so it must not hide the catalogue card.
                return FakeRpcResponse(
                    [
                        {
                            "id": str(other_listing_id),
                            "product_id": None,
                            "title_override": "Other shop paper",
                            "status": "active",
                            "vendors": {"status": "active"},
                        }
                    ]
                    if str(other_listing_id) in ids
                    else []
                )
            return FakeRpcResponse([])

    class _Client(FakeSupabaseClient):
        def table(self, name: str) -> _Query:
            return _Query(name)

    monkeypatch.setattr("app.services.search.fetch_query_embedding", _no_embedding)
    result = asyncio.run(run_search(_Client(handler), query="paper"))
    kinds = [hit.entity_kind for hit in result.results]
    assert kinds == ["product", "listing"]
    assert result.results[0].entity_id == str(product_id)
    assert result.results[0].slug == "a4-copy-paper-ream"


@pytest.mark.parametrize(
    ("price_min", "kind", "totals", "expected"),
    [
        (None, None, False, ["listing"]),
        (None, "supplies", True, ["listing"]),
        (None, "products", True, ["listing"]),
        # The K50 listing is filtered out, so the K50 to K500 product must stay.
        (40_000, None, False, ["product"]),
        (40_000, "products", True, ["product"]),
    ],
)
def test_search_folds_a_product_only_into_a_listing_that_passes_the_filters(
    monkeypatch: pytest.MonkeyPatch,
    price_min: int | None,
    kind: Any,
    totals: bool,
    expected: list[str],
) -> None:
    import asyncio

    from app.services.search import run_search

    product_id = UUID("a0000133-0000-4000-8000-0000000000a4")
    listing_id = UUID("1036bd7b-f861-9ea2-b97c-0ddbf22eb2ee")

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        return [
            _hit(
                entity_id=product_id,
                title="A4 Copy Paper Ream",
                entity_kind="product",
                category_path="office/paper",
                price_min_ngwee=5_000,
                price_max_ngwee=50_000,
                score=1.2,
            ),
            _hit(
                entity_id=listing_id,
                title="A4 Copy Paper Ream",
                entity_kind="listing",
                category_path="office/paper",
                price_min_ngwee=5_000,
                price_max_ngwee=5_000,
                score=1.0,
            ),
        ]

    class _Query(_EmptyTableQuery):
        def __init__(self, table: str) -> None:
            self._table = table
            self._wholesale_only = False

        def select(self, *_a: Any, **_k: Any) -> _Query:
            return self

        def in_(self, *_a: Any) -> _Query:
            return self

        def eq(self, column: str, value: Any) -> _Query:
            if column == "wholesale":
                self._wholesale_only = bool(value)
            return self

        def order(self, *_a: Any, **_k: Any) -> _Query:
            return self

        def execute(self) -> FakeRpcResponse:
            if self._wholesale_only:
                return FakeRpcResponse([])
            if self._table == "products":
                return FakeRpcResponse([{"id": str(product_id), "slug": "a4"}])
            if self._table == "vendor_listings":
                return FakeRpcResponse(
                    [
                        {
                            "id": str(listing_id),
                            "product_id": str(product_id),
                            "status": "active",
                            "products": {"slug": "a4", "status": "active"},
                        }
                    ]
                )
            return FakeRpcResponse([])

    class _Client(FakeSupabaseClient):
        def table(self, name: str) -> _Query:
            return _Query(name)

    monkeypatch.setattr("app.services.search.fetch_query_embedding", _no_embedding)
    result = asyncio.run(
        run_search(
            _Client(handler),
            query="paper",
            kind=kind,
            price_min_ngwee=price_min,
            include_kind_totals=totals,
        )
    )
    assert [hit.entity_kind for hit in result.results] == expected
    assert result.total == 1
    # The category counts the pair once, whichever of the two survived.
    if kind == "supplies":
        assert result.facets is None
    else:
        assert result.facets is not None
        assert [bucket.count for bucket in result.facets.categories] == [1]


def _search_listing_hit(listing_id: UUID) -> SearchHit:
    return SearchHit.model_validate(
        _hit(
            entity_id=listing_id,
            title="Search listing",
            entity_kind="listing",
        )
    )


def test_attach_route_slugs_retains_active_standalone_listing() -> None:
    listing_id = UUID("00000000-0000-4000-8000-0000000004b1")
    client = FakeClientWithListings(
        _default_rpc_handler,
        [
            {
                "id": str(listing_id),
                "product_id": None,
                "title_override": "Standalone search listing",
                "status": "active",
                "vendors": {"status": "active"},
            }
        ],
    )

    hits = attach_route_slugs(client, [_search_listing_hit(listing_id)])

    assert len(hits) == 1
    assert hits[0].entity_id == str(listing_id)
    assert hits[0].slug is None


@pytest.mark.parametrize("title_override", [None, "", "   "])
def test_attach_route_slugs_drops_standalone_listing_without_title(
    title_override: str | None,
) -> None:
    listing_id = UUID("00000000-0000-4000-8000-0000000004b3")
    client = FakeClientWithListings(
        _default_rpc_handler,
        [
            {
                "id": str(listing_id),
                "product_id": None,
                "title_override": title_override,
                "status": "active",
                "vendors": {"status": "active"},
            }
        ],
    )

    hits = attach_route_slugs(client, [_search_listing_hit(listing_id)])

    assert hits == []


def test_attach_route_slugs_resolves_active_canonical_listing() -> None:
    listing_id = UUID("00000000-0000-4000-8000-0000000004b2")
    client = FakeClientWithListings(
        _default_rpc_handler,
        [
            {
                "id": str(listing_id),
                "product_id": "00000000-0000-4000-8000-0000000009b2",
                "status": "active",
                "vendors": {"status": "active"},
                "products": {"slug": "itel-a70", "status": "active"},
            }
        ],
    )

    hits = attach_route_slugs(client, [_search_listing_hit(listing_id)])

    assert len(hits) == 1
    assert hits[0].slug == "itel-a70"


@pytest.mark.parametrize(
    "row",
    [
        {
            "product_id": "00000000-0000-4000-8000-0000000009c1",
            "status": "paused",
            "vendors": {"status": "active"},
            "products": {"slug": "paused-listing", "status": "active"},
        },
        {
            "product_id": "00000000-0000-4000-8000-0000000009c2",
            "status": "active",
            "vendors": {"status": "suspended"},
            "products": {"slug": "inactive-vendor", "status": "active"},
        },
        {
            "product_id": "00000000-0000-4000-8000-0000000009c3",
            "status": "active",
            "vendors": {"status": "active"},
            "products": None,
        },
        {
            "product_id": "00000000-0000-4000-8000-0000000009c4",
            "status": "active",
            "vendors": {"status": "active"},
            "products": {"slug": "inactive-product", "status": "pending_moderation"},
        },
    ],
    ids=["inactive-listing", "inactive-vendor", "missing-product", "inactive-product"],
)
def test_attach_route_slugs_drops_unroutable_canonical_listing(
    row: dict[str, Any],
) -> None:
    listing_id = UUID("00000000-0000-4000-8000-0000000004c1")
    client = FakeClientWithListings(
        _default_rpc_handler,
        [{"id": str(listing_id), **row}],
    )

    hits = attach_route_slugs(client, [_search_listing_hit(listing_id)])

    assert hits == []


def test_search_hides_wholesale_listings_from_consumers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from app.services.search import run_search

    monkeypatch.setattr("app.services.search.fetch_query_embedding", _no_embedding)
    result = asyncio.run(
        run_search(_charger_client(), query="charger", include_wholesale=False)
    )
    ids = {hit.entity_id for hit in result.results}
    assert str(RETAIL_LISTING_ID) in ids
    assert str(WHOLESALE_LISTING_ID) not in ids
    assert result.total == 1


def test_search_shows_wholesale_listings_to_verified_business(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from app.services.search import run_search

    monkeypatch.setattr("app.services.search.fetch_query_embedding", _no_embedding)
    result = asyncio.run(
        run_search(_charger_client(), query="charger", include_wholesale=True)
    )
    ids = {hit.entity_id for hit in result.results}
    assert str(RETAIL_LISTING_ID) in ids
    assert str(WHOLESALE_LISTING_ID) in ids
    assert result.total == 2


def test_suggest_hides_wholesale_listings_from_consumers() -> None:
    from app.services.search import run_suggest

    suggestions = run_suggest(
        _charger_client(), query="charger", include_wholesale=False
    ).suggestions
    titles = {item.title for item in suggestions}
    assert "Single Phone Charger" in titles
    assert "Bulk Chargers — carton of 50" not in titles


def test_zero_result_is_logged(
    fake_supabase: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.services.search import run_search

    def empty_handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        return []

    empty_client = FakeSupabaseClient(empty_handler)
    monkeypatch.setattr(
        "app.services.search.fetch_query_embedding",
        _semantic_embedding_fetcher,
    )

    with caplog.at_level("INFO"):
        import asyncio

        result = asyncio.run(
            run_search(
                empty_client,
                query="absolutely-nothing-matches-xyz",
            )
        )

    assert result.total == 0
    assert any(record.message == "search_zero_result" for record in caplog.records)


def test_search_forwards_anonymous_analytics_session_to_query_log(
    search_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OD-8: the optional X-Analytics-Session header reaches the search log (never authz)."""
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "app.services.search.log_search_query", lambda **kwargs: calls.append(kwargs)
    )
    sid = "0d080000-0000-4000-8000-000000000001"
    resp = search_client.get(
        "/search", params={"q": "itel"}, headers={"X-Analytics-Session": sid}
    )
    assert resp.status_code == 200
    assert calls[-1]["session_id"] == sid
    assert search_client.get("/search", params={"q": "itel"}).status_code == 200
    assert calls[-1]["session_id"] is None
    too_long = search_client.get(
        "/search", params={"q": "itel"}, headers={"X-Analytics-Session": "x" * 37}
    )
    assert too_long.status_code == 422
