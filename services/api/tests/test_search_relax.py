from __future__ import annotations

import asyncio
from typing import Any

import pytest
from app.services.search import run_search
from app.services.search.relax import relaxed_queries, retry_relaxed
from tests.test_search import FakeSupabaseClient, _EmptyTableQuery
from tests.test_search_relevance import _hit


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("cheap phone under 2000", ["phone"]),
        ("where can i buy cement in lusaka", ["cement"]),
        ("tires", ["tyres"]),
        ("tshirt", ["t shirt"]),
        ("refrigerator", ["fridge"]),
        ("where can i buy headphones in lusaka", ["headphones", "earbuds"]),
        ("gaming laptop", []),
        ("charger for iphone", ["charger iphone"]),
        ("shoes for men size 10", ["shoes men size 10"]),
        ("tv under 5000 55 inch", ["tv 55 inch"]),
        ("phone under K500", ["phone"]),
        ("phone under K1,500", ["phone"]),
        ("phone over K500", ["phone"]),
        ("iphone 8", []),
        ("do you sell a 15", ["a 15"]),
        ("price gun", []),
        ("good girl", []),
        ("get well card", []),
        ("best phone", []),
        ("mobile router", []),
        ("where can i get a sofa", ["sofa"]),
        ("can i find a kettle", ["kettle"]),
        ("battery above 100 ah", []),
        ("router up to 1200mbps", ["router up 1200mbps"]),
        ("monitor above 144hz", []),
        ("scale up to 300 kgs", ["scale up 300 kgs"]),
        ("inverter kw 5", []),
        ("generator kw 10", []),
        ("new balance shoes", []),
        ("zambia flag", []),
        ("tank under 5000 litres", []),
        ("phone under 5000", ["phone"]),
        ("phone max k2000", []),
        ("air max k2000", []),
        ("iphone 15 pro max k15000", []),
        ("phone around k2000", ["phone"]),
        ("vitamin a", []),
        ("jerry can", []),
        ("watering can", []),
        ("samsung a 15", []),
        ("core i 5 laptop", []),
        ("budget 32 inch tv", []),
        ("budget 2 plate stove", []),
        ("tv under 55 inch", []),
        ("fridge under 200 litres", []),
        ("inverter 5 kw 48 volt", []),
        ("where can i buy a fridge in lusaka", ["fridge"]),
        ("i need a laptop bag", ["laptop bag"]),
        ("vitamin c", []),
        ("logitech k380", []),
        ("redmi k50", []),
        ("air max 270", []),
        ("iphone 15 pro max 256", []),
        ("size 8 shoes for men", ["size 8 shoes men"]),
        ("type c charger", []),
        ("iphone 15", []),
        ("size 10", []),
        ("air max 90", []),
        ("phone under 2 000", ["phone"]),
        ("samsung tv under 5,000", ["samsung tv"]),
    ],
)
def test_relaxed_queries(query: str, expected: list[str]) -> None:
    assert relaxed_queries(query) == expected


def test_relaxed_queries_empty_when_nothing_would_change() -> None:
    assert relaxed_queries("cement") == []
    assert relaxed_queries("   ") == []
    assert relaxed_queries("the of in") == []


def test_retry_relaxed_returns_first_variant_with_results() -> None:
    asked: list[str] = []

    def search(variant: str) -> list[str]:
        asked.append(variant)
        return {"headphones": ["a", "b"], "earbuds": ["c"]}.get(variant, [])

    assert retry_relaxed("where can i buy headphones in lusaka", search) == ["a", "b"]
    assert asked == ["headphones"]


def test_retry_relaxed_stops_at_the_first_failure() -> None:
    asked: list[str] = []

    def search(variant: str) -> list[str]:
        asked.append(variant)
        raise RuntimeError("rpc timeout")

    assert retry_relaxed("where can i buy headphones", search) == []
    assert asked == ["headphones"]


def test_charga_style_typo_still_matches_charger() -> None:
    from app.services.search.relevance import apply_relevance_guard

    charger = _hit("Samsung Phone Charger 25W")
    unrelated = _hit("Cooking Oil 5 Litres")
    assert apply_relevance_guard([charger, unrelated], query="charga") == [charger]


def _row(title: str) -> dict[str, Any]:
    return {
        "id": f"id-{title}",
        "entity_kind": "product",
        "entity_id": f"id-{title}",
        "title": title,
        "body": None,
        "category_path": None,
        "price_min_ngwee": 10000,
        "price_max_ngwee": 10000,
        "lat": None,
        "lng": None,
        "locale_terms": None,
        "boost_signals": {},
        "rrf_score": 1.0,
    }


class _Client(FakeSupabaseClient):
    def table(self, _name: str) -> _EmptyTableQuery:
        return _EmptyTableQuery()


async def _no_embedding(_query: str) -> list[float] | None:
    return None


def test_empty_strict_search_falls_back_to_relaxed_query() -> None:
    asked: list[str] = []

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        asked.append(str(params["query"]))
        return [_row("Cement 50kg Lafarge")] if params["query"] == "cement" else []

    result = asyncio.run(
        run_search(
            _Client(handler),
            query="where can i buy cement in lusaka",
            embedding_fetcher=_no_embedding,
        )
    )
    assert [h.title for h in result.results] == ["Cement 50kg Lafarge"]
    assert asked[0] == "where can i buy cement in lusaka"
    assert "cement" in asked


def test_fallback_hits_survive_the_guard_through_the_swapped_word() -> None:
    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        return [_row("Toyota Hilux Tyres 265/65R17")] if params["query"] == "tyres" else []

    result = asyncio.run(
        run_search(_Client(handler), query="tires", embedding_fetcher=_no_embedding)
    )
    assert [h.title for h in result.results] == ["Toyota Hilux Tyres 265/65R17"]


def test_fallback_is_not_used_when_strict_search_has_results() -> None:
    asked: list[str] = []

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name != "search_rrf":
            return []
        asked.append(str(params["query"]))
        return [_row("Samsung Galaxy A15")]

    asyncio.run(run_search(_Client(handler), query="samsung a15", embedding_fetcher=_no_embedding))
    assert asked == ["samsung a15"]


def test_facets_come_from_the_visible_results_after_a_fallback() -> None:
    facet_calls: list[str] = []

    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name == "search_query_facets":
            facet_calls.append(str(params.get("query")))
            return []
        if name != "search_rrf":
            return []
        return [_row("Cement 50kg Lafarge")] if params["query"] == "cement" else []

    result = asyncio.run(
        run_search(
            _Client(handler), query="buy cement", kind="products", embedding_fetcher=_no_embedding
        )
    )
    assert result.total == 1
    assert facet_calls == []
    assert result.facets is not None


def test_error_in_every_fallback_still_returns_an_empty_answer() -> None:
    def handler(name: str, params: dict[str, Any]) -> list[Any]:
        if name == "expand_search_terms":
            return [str(params.get("p_query", ""))]
        if name == "search_rrf" and params["query"] != "where can i buy cement in lusaka":
            raise RuntimeError("timeout")
        return []

    result = asyncio.run(
        run_search(
            _Client(handler),
            query="where can i buy cement in lusaka",
            embedding_fetcher=_no_embedding,
        )
    )
    assert result.total == 0


def test_guard_still_sees_a_typo_match_late_in_a_long_description() -> None:
    from app.services.search.relevance import apply_relevance_guard

    long_body = " ".join(f"word{i}" for i in range(80)) + " chitenge"
    service = _hit("Fabric tailoring", kind="service", body=long_body)
    assert apply_relevance_guard([service], query="chitange") == [service]
