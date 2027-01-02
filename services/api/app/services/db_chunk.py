"""Chunk large PostgREST ``.in_()`` id lists to keep GET URLs under proxy limits."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from functools import partial
from typing import Any

DEFAULT_IN_CHUNK_SIZE = 100
POSTGREST_PAGE_SIZE = 1000
# Half of PostgREST's 1,000-row cap, so a full page is never one the server cut short.
FETCH_ALL_PAGE_SIZE = 500
FETCH_ALL_MAX_ROWS = 100_000


def unique_preserve_order(ids: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(ids))


def chunk_ids(ids: Sequence[str], *, size: int = DEFAULT_IN_CHUNK_SIZE) -> list[list[str]]:
    unique = unique_preserve_order(ids)
    if not unique:
        return []
    return [unique[index : index + size] for index in range(0, len(unique), size)]


def _rows_from_response(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None) or []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def chunked_in_query(
    ids: Sequence[str],
    *,
    chunk_size: int = DEFAULT_IN_CHUNK_SIZE,
    run: Callable[[list[str]], Any],
) -> list[dict[str, Any]]:
    """Run ``run(chunk_ids)`` per chunk and concatenate row dicts from each response."""
    if not ids:
        return []
    merged: list[dict[str, Any]] = []
    for chunk in chunk_ids(ids, size=chunk_size):
        merged.extend(_rows_from_response(run(chunk)))
    return merged


def fetch_all_rows(
    build: Callable[[], Any],
    *,
    key: str = "id",
    page_size: int = FETCH_ALL_PAGE_SIZE,
) -> list[dict[str, Any]]:
    """Read every row of a query, however many there are.

    PostgREST silently stops at 1,000 rows, so a plain ``.execute()`` can return a
    short list that looks complete. ``build`` returns a fresh filtered query for each
    page. ``key`` is a unique, selected column; pages follow it, so rows added or
    removed while reading can't shift another row out of the result. Raises at
    ``FETCH_ALL_MAX_ROWS`` rather than return a partial list or read without end.
    """
    rows: list[dict[str, Any]] = []
    last: Any = None
    while True:
        query = build()
        if last is not None:
            query = query.gt(key, last)
        page = _rows_from_response(query.order(key).limit(page_size).execute())
        rows.extend(page)
        if len(page) < page_size:
            return rows
        if len(rows) >= FETCH_ALL_MAX_ROWS:
            raise RuntimeError(f"query returned {FETCH_ALL_MAX_ROWS} rows or more")
        last = page[-1][key]


def fetch_all_in(
    ids: Sequence[str],
    build: Callable[[list[str]], Any],
    *,
    key: str = "id",
) -> list[dict[str, Any]]:
    """``fetch_all_rows`` for each chunk of a long ``.in_()`` id list."""
    rows: list[dict[str, Any]] = []
    for chunk in chunk_ids(ids):
        rows.extend(fetch_all_rows(partial(build, chunk), key=key))
    return rows
