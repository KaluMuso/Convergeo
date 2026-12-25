"""An AI illustration can never become the product photo through attach, delete or reorder."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest
from app.errors import AppError
from app.routers import listing_images as li

VENDOR = "11111111-1111-4111-8111-111111111111"
LISTING = "33333333-3333-4333-8333-333333333333"
REAL1 = f"listings/{VENDOR}/photo1"
REAL2 = f"listings/{VENDOR}/photo2"
ILLUS = f"listings/{VENDOR}/illustration/ai_s_0"
IDS = {
    "a": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "b": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
    "c": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
}


class Q:
    def __init__(self, rows: list[dict[str, Any]], log: list[tuple[str, Any]]) -> None:
        self.rows, self.log, self.mode = rows, log, "select"
        self.payload: dict[str, Any] | None = None
        self.flt: dict[str, Any] = {}

    def select(self, *_a: Any) -> Q:
        return self

    def order(self, *_a: Any, **_k: Any) -> Q:
        return self

    def eq(self, k: str, v: Any) -> Q:
        self.flt[k] = v
        return self

    def delete(self) -> Q:
        self.mode = "delete"
        return self

    def update(self, payload: dict[str, Any]) -> Q:
        self.mode, self.payload = "update", payload
        return self

    def insert(self, payload: dict[str, Any]) -> Q:
        self.mode, self.payload = "insert", payload
        return self

    def execute(self) -> SimpleNamespace:
        if self.mode != "select":
            self.log.append((self.mode, self.payload or self.flt))
            if self.mode == "insert":
                return SimpleNamespace(
                    data=[{"id": IDS["c"], "listing_id": LISTING, **(self.payload or {})}]
                )
        return SimpleNamespace(data=list(self.rows))


class Client:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.log: list[tuple[str, Any]] = []
        self.client = self

    def table(self, _name: str) -> Q:
        return Q(self.rows, self.log)


def _rows(*pairs: tuple[str, str]) -> list[dict[str, Any]]:
    return [
        {"id": IDS[k], "listing_id": LISTING, "position": i + 1, "cloudinary_public_id": pid}
        for i, (k, pid) in enumerate(pairs)
    ]


def _writes(c: Client, mode: str) -> list[Any]:
    return [x for m, x in c.log if m == mode]


def test_delete_the_only_real_photo_is_refused_while_an_illustration_remains() -> None:
    c = Client(_rows(("a", REAL1), ("b", ILLUS)))
    with pytest.raises(AppError) as err:
        li.detach_listing_image(LISTING, IDS["a"], ({}, {}), c)
    assert err.value.code == "illustration_not_a_photo"
    assert _writes(c, "delete") == []


def test_delete_a_real_photo_is_fine_when_another_real_photo_takes_slot_one() -> None:
    c = Client(_rows(("a", REAL1), ("b", REAL2), ("c", ILLUS)))
    li.detach_listing_image(LISTING, IDS["a"], ({}, {}), c)
    assert len(_writes(c, "delete")) == 1


def test_delete_the_illustration_itself_is_fine() -> None:
    c = Client(_rows(("a", REAL1), ("b", ILLUS)))
    li.detach_listing_image(LISTING, IDS["b"], ({}, {}), c)
    assert len(_writes(c, "delete")) == 1


def test_reorder_an_illustration_to_slot_one_is_refused() -> None:
    c = Client(_rows(("a", REAL1), ("b", ILLUS)))
    body = li.ReorderImagesRequest(image_ids=[IDS["b"], IDS["a"]])
    with pytest.raises(AppError) as err:
        li.reorder_listing_images(LISTING, body, ({}, {}), c)
    assert err.value.code == "illustration_not_a_photo"
    assert _writes(c, "update") == []


def test_reorder_with_a_real_photo_first_is_fine() -> None:
    c = Client(_rows(("a", REAL1), ("b", REAL2), ("c", ILLUS)))
    body = li.ReorderImagesRequest(image_ids=[IDS["b"], IDS["a"], IDS["c"]])
    li.reorder_listing_images(LISTING, body, ({}, {}), c)
    assert _writes(c, "update")


def test_attach_refuses_an_illustration_id_in_any_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    c = Client(_rows(("a", REAL1)))
    monkeypatch.setattr(li, "_load_vendor_for_owner", lambda *_a, **_k: {"id": VENDOR})
    monkeypatch.setattr(
        li,
        "_load_listing",
        lambda *_a, **_k: {"id": LISTING, "vendor_id": VENDOR, "status": "draft"},
    )
    for position in (None, 1, 2):
        body = li.AttachImageRequest(cloudinary_public_id=ILLUS, position=position)
        with pytest.raises(AppError) as err:
            li.attach_listing_image(LISTING, body, cast(Any, SimpleNamespace(id="u")), c)
        assert err.value.code == "illustration_not_a_photo"
    assert _writes(c, "insert") == []
