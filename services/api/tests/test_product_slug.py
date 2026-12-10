from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from app.routers.vendor_listings import _unique_product_slug


def _service(taken: set[str]) -> Any:
    def table(_name: str) -> MagicMock:
        state: dict[str, str] = {}
        query = MagicMock()
        query.select.return_value = query
        query.maybe_single.return_value = query

        def eq(_column: str, value: str) -> MagicMock:
            state["slug"] = value
            return query

        query.eq.side_effect = eq
        query.execute.side_effect = lambda: SimpleNamespace(
            data={"id": "x"} if state["slug"] in taken else None
        )
        return query

    service = MagicMock()
    service.client.table.side_effect = table
    return service


def test_free_name_keeps_clean_slug() -> None:
    assert _unique_product_slug(_service(set()), "A4 Copy Paper Ream") == "a4-copy-paper-ream"


def test_clash_adds_brand() -> None:
    slug = _unique_product_slug(_service({"a4-copy-paper-ream"}), "A4 Copy Paper Ream", "Double A")
    assert slug == "a4-copy-paper-ream-double-a"


def test_clash_without_usable_brand_adds_short_id_not_counter() -> None:
    slug = _unique_product_slug(_service({"a4-copy-paper-ream"}), "A4 Copy Paper Ream")
    assert slug.startswith("a4-copy-paper-ream-")
    suffix = slug.removeprefix("a4-copy-paper-ream-")
    assert len(suffix) == 6 and suffix != "1"


def test_clash_on_name_and_brand_falls_back_to_short_id() -> None:
    taken = {"a4-copy-paper-ream", "a4-copy-paper-ream-double-a"}
    slug = _unique_product_slug(_service(taken), "A4 Copy Paper Ream", "Double A")
    assert slug not in taken
    assert len(slug.removeprefix("a4-copy-paper-ream-")) == 6


def test_brand_already_in_name_is_not_repeated() -> None:
    slug = _unique_product_slug(_service({"double-a-paper"}), "Double A Paper", "Double A")
    assert not slug.endswith("double-a-double-a")
    assert slug != "double-a-paper"
