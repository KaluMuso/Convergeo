from __future__ import annotations

import asyncio
from typing import Any

import pytest
from app.services.search import run_search
from app.services.search.relax import relaxed_queries, retry_relaxed
from app.services.search.relevance import rank_by_token_coverage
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
        ("gaming laptop", ["laptop", "gaming"]),
        ("dell laptop", ["laptop", "dell"]),
        ("phone under K500", ["phone"]),
    ],
)
def test_relaxed_queries(query: str, expected: list[str]) -> None:
    assert relaxed_queries(query) == expected


def test_relaxed_queries_empty_when_nothing_would_change() -> None:
    assert relaxed_queries("cement") == []
    assert relaxed_queries("   ") == []
    assert relaxed_queries("the of in") == []


def test_retry_relaxed_merges_variants_without_duplicates() -> None:
    answers = {"laptop": ["a", "b"], "gaming": ["b", "c"]}
    assert retry_relaxed("gaming laptop", lambda v: answers.get(v, []), key=lambda x: x) == [
        "a",
        "b",
        "c",
    ]


def test_coverage_rerank_puts_hits_with_more_query_words_first() -> None:
    charger = _hit("Samsung Phone Charger 25W")
    galaxy = _hit("Samsung Galaxy A15", category_path="electronics/phones")
    case = _hit("Phone Case Tecno Spark")
    ranked = rank_by_token_coverage([case, charger, galaxy], query="samsung phone")
    assert [h.title for h in ranked[:2]] == [charger.title, galaxy.title]
    assert ranked[2] is case


def test_coverage_rerank_keeps_order_for_one_word_queries_and_ties() -> None:
    first, second = _hit("Hisense 43 inch TV"), _hit("Hisense 32 inch TV")
    assert rank_by_token_coverage([first, second], query="tv") == [first, second]
    assert rank_by_token_coverage([first, second], query="hisense tv") == [first, second]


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
