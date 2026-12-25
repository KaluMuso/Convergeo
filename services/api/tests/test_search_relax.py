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
        ("where can i buy headphones in lusaka", ["headphones", "earbuds"]),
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


def test_retry_relaxed_returns_first_variant_with_results() -> None:
    asked: list[str] = []

    def search(variant: str) -> list[str]:
        asked.append(variant)
        return {"laptop": ["a", "b"], "gaming": ["c"]}.get(variant, [])

    assert retry_relaxed("gaming laptop", search) == ["a", "b"]
    assert asked == ["laptop"]


def test_retry_relaxed_skips_a_failing_variant() -> None:
    def search(variant: str) -> list[str]:
        if variant == "laptop":
            raise RuntimeError("rpc timeout")
        return ["c"]

    def always_fails(_variant: str) -> list[str]:
        raise RuntimeError("rpc down")

    assert retry_relaxed("gaming laptop", search) == ["c"]
    assert retry_relaxed("gaming laptop", always_fails) == []


def test_filler_words_do_not_reorder_results() -> None:
    fridge = _hit("Hisense Fridge 200L")
    painting = _hit("Painting services in Lusaka", kind="service")
    ranked = rank_by_token_coverage([fridge, painting], query="fridge for sale in lusaka")
    assert ranked == [fridge, painting]


def test_short_words_match_whole_words_only() -> None:
    tin = _hit("Tomato Paste Tin")
    blanket = _hit("Baby Fleece Blanket", body="warm for night")
    ranked = rank_by_token_coverage([tin, blanket], query="baby blanket in tin")
    assert ranked[0] is blanket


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


def test_coverage_rerank_is_bounded_and_skips_long_questions() -> None:
    long_query = "something to keep my food cold in the hot weather season"
    first, second = _hit("Dog Food 5kg"), _hit("Fridge 2 Door 300L")
    assert rank_by_token_coverage([first, second], query=long_query) == [first, second]


def test_coverage_rerank_ignores_words_beyond_the_synonym_cap() -> None:
    import time

    hits = [_hit(f"item {i}", body=" ".join(f"word{j}" for j in range(400))) for i in range(100)]
    started = time.perf_counter()
    rank_by_token_coverage(
        hits,
        query="red blue",
        expanded_query="red blue " + " ".join(f"syn{i}" for i in range(60)),
    )
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("query", "better", "worse"),
    [
        ("samsung tv", "Samsung TVs 43in", "Samsung Remote for Table"),
        ("nike shoes", "Nike Air Max Shoes", "Nike Shorts"),
        ("samsung phone", "Samsung Phone Charger", "Samsung Headphones"),
        ("dining table", "Dining Table 6 Seater", "Portable dining chair"),
        ("rice 5kg", "White Rice 5 kg", "Dog Food with Rice"),
    ],
)
def test_coverage_matches_whole_words_not_pieces_of_words(
    query: str, better: str, worse: str
) -> None:
    ranked = rank_by_token_coverage([_hit(worse), _hit(better)], query=query)
    assert [h.title for h in ranked] == [better, worse]


def test_guard_still_sees_a_typo_match_late_in_a_long_description() -> None:
    from app.services.search.relevance import apply_relevance_guard

    long_body = " ".join(f"word{i}" for i in range(80)) + " chitenge"
    service = _hit("Fabric tailoring", kind="service", body=long_body)
    assert apply_relevance_guard([service], query="chitange") == [service]


@pytest.mark.parametrize(
    ("query", "joined", "other"),
    [
        ("power bank", "Powerbank 10000mAh", "Power Strip 4 Way"),
        ("smart watch", "Smartwatch Series 5", "Smart TV 43 inch"),
        ("air fryer", "Airfryer 5L", "Deep Fryer"),
        ("mealie meal", "Mealiemeal 25kg", "Meal prep containers"),
        ("ear buds", "Oraimo Earbuds", "Ear Thermometer"),
    ],
)
def test_joined_spelling_in_a_title_counts_for_both_query_words(
    query: str, joined: str, other: str
) -> None:
    ranked = rank_by_token_coverage([_hit(other), _hit(joined)], query=query)
    assert ranked[0].title == joined


def test_long_description_does_not_hide_category_words() -> None:
    galaxy = _hit(
        "Samsung Galaxy A15",
        body=" ".join(f"spec{i}" for i in range(70)),
        category_path="electronics/phones",
    )
    charger = _hit("Samsung Charger Fast")
    assert rank_by_token_coverage([charger, galaxy], query="samsung phone")[0] is galaxy
