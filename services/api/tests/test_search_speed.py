"""Search waits for its independent lookups together, and reuses a query's vector.

Overlap is proved with barriers, not wall-clock time: each patched lookup waits for the
others, so running them one after another breaks the barrier and fails the test.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import pytest
from app.services import search
from app.services.search import embedding_cache


def _hit(kind: str, n: int) -> search.SearchHit:
    return search.SearchHit(
        id=f"doc-{n}", entity_kind=kind, entity_id=f"{kind}-{n}", title="Paper", rrf_score=1 / n
    )


def _keep(barrier: threading.Barrier, *ids: str) -> Any:
    def lookup(_client: Any, hits: list[search.SearchHit], **_kwargs: Any) -> list[Any]:
        barrier.wait(timeout=5)
        return [hit for hit in hits if hit.id in ids]

    return lookup


@pytest.mark.parametrize(("include_wholesale", "parties"), [(False, 3), (True, 2)])
def test_visibility_filters_run_together_and_all_must_pass(
    monkeypatch: pytest.MonkeyPatch, include_wholesale: bool, parties: int
) -> None:
    hits = [_hit("listing", n) for n in (1, 2, 3, 4)]
    barrier = threading.Barrier(parties)
    monkeypatch.setattr(search, "drop_wholesale_listing_hits", _keep(barrier, "doc-1", "doc-2"))
    monkeypatch.setattr(search, "drop_demo_listing_hits", _keep(barrier, "doc-1", "doc-2", "doc-3"))
    monkeypatch.setattr(search, "attach_route_slugs", _keep(barrier, "doc-2", "doc-3", "doc-4"))

    visible = asyncio.run(search._visible_hits(object(), hits, include_wholesale=include_wholesale))

    expected = ["doc-2", "doc-3"] if include_wholesale else ["doc-2"]
    assert [hit.id for hit in visible] == expected


def test_page_enrichment_runs_together_and_keeps_both(monkeypatch: pytest.MonkeyPatch) -> None:
    barrier = threading.Barrier(2)

    def stamp(field: str, value: Any) -> Any:
        def attach(_client: Any, hits: list[search.SearchHit]) -> list[search.SearchHit]:
            barrier.wait(timeout=5)
            return [hit.model_copy(update={field: value}) for hit in hits]

        return attach

    monkeypatch.setattr(search, "attach_open_now", stamp("is_open_now", True))
    monkeypatch.setattr(search, "attach_hit_images", stamp("image_public_id", "listings/a"))

    [hit] = asyncio.run(search._enrich_page(object(), [_hit("listing", 1)]))

    assert (hit.is_open_now, hit.image_public_id) == (True, "listings/a")


def _counting_fetcher(results: list[list[float] | None]) -> tuple[Any, list[str]]:
    asked: list[str] = []

    async def fetch(query: str) -> list[float] | None:
        asked.append(query)
        return results.pop(0)

    return embedding_cache.cached_fetcher(fetch), asked


def test_a_repeated_query_reuses_its_vector() -> None:
    fetch, asked = _counting_fetcher([[1.0], [2.0]])

    async def run() -> list[list[float] | None]:
        return [await fetch("paper"), await fetch("paper"), await fetch("pens")]

    assert asyncio.run(run()) == [[1.0], [1.0], [2.0]]
    assert asked == ["paper", "pens"]


def test_a_failed_fetch_is_not_cached() -> None:
    fetch, asked = _counting_fetcher([None, [3.0]])

    async def run() -> list[list[float] | None]:
        return [await fetch("paper"), await fetch("paper")]

    assert asyncio.run(run()) == [None, [3.0]]
    assert asked == ["paper", "paper"]


def test_an_expired_vector_is_fetched_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embedding_cache, "TTL_SECONDS", -1.0)
    fetch, asked = _counting_fetcher([[1.0], [2.0]])

    async def run() -> list[list[float] | None]:
        return [await fetch("paper"), await fetch("paper")]

    assert asyncio.run(run()) == [[1.0], [2.0]]
    assert len(asked) == 2


def test_the_cache_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embedding_cache, "MAX_ENTRIES", 2)
    fetch, asked = _counting_fetcher([[1.0], [2.0], [3.0], [4.0]])

    async def run() -> None:
        for query in ("a", "b", "c", "a"):
            await fetch(query)

    asyncio.run(run())
    assert asked == ["a", "b", "c", "a"]
