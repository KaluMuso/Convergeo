"""Admin photo routes refuse an AI illustration (pack CSV photos, shared product photos)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
from app.errors import AppError
from app.routers import admin_vendor_pack as pack
from app.routers import admin_vendor_plans as plans

VENDOR = "11111111-1111-4111-8111-111111111111"
PRODUCT = UUID("55555555-5555-4555-8555-555555555555")
LISTING_IMAGE = UUID("66666666-6666-4666-8666-666666666666")
REAL = f"listings/{VENDOR}/photo1"
ILLUS = f"listings/{VENDOR}/illustration/ai_s_0"


def test_pack_csv_refuses_an_illustration_id() -> None:
    ids, errors = pack._parse_photos(f"{REAL};{ILLUS}", folder_prefix="")
    assert ids == [REAL]
    assert any("illustration" in e for e in errors)


def test_pack_csv_with_only_an_illustration_gets_no_photo() -> None:
    ids, errors = pack._parse_photos(ILLUS, folder_prefix="listings")
    assert ids == []
    assert errors


class _Q:
    def __init__(self, rows: list[dict[str, Any]], inserted: list[Any]) -> None:
        self.rows, self.inserted = rows, inserted

    def __getattr__(self, _n: str) -> Any:
        return lambda *_a, **_k: self

    def insert(self, payload: Any) -> _Q:
        self.inserted.append(payload)
        return self

    def execute(self) -> SimpleNamespace:
        return SimpleNamespace(data=list(self.rows))


class _Client:
    def __init__(self, listing_rows: list[dict[str, Any]]) -> None:
        self.listing_rows = listing_rows
        self.inserted: list[Any] = []

    def table(self, name: str) -> _Q:
        return _Q(self.listing_rows if name == "listing_images" else [], self.inserted)


@pytest.fixture
def _no_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plans, "_limit", lambda *_a, **_k: None)
    monkeypatch.setattr(plans, "_require_product", lambda *_a, **_k: None)


def _add(body: Any, client: _Client) -> Any:
    return plans.add_product_image(
        PRODUCT,
        body,
        SimpleNamespace(client=client),
        cast(Any, SimpleNamespace(record=lambda **_k: None)),
        cast(Any, SimpleNamespace(id="admin-1")),
    )


@pytest.mark.usefixtures("_no_guards")
def test_add_product_photo_refuses_an_illustration_by_public_id() -> None:
    client = _Client([])
    with pytest.raises(AppError) as err:
        _add(plans.ProductImageCreate(cloudinary_public_id=ILLUS), client)
    assert err.value.http_status == 422
    assert client.inserted == []


@pytest.mark.usefixtures("_no_guards")
def test_add_product_photo_refuses_an_illustration_via_a_listing_image() -> None:
    client = _Client([{"id": str(LISTING_IMAGE), "cloudinary_public_id": ILLUS}])
    with pytest.raises(AppError) as err:
        _add(plans.ProductImageCreate(listing_image_id=LISTING_IMAGE), client)
    assert err.value.http_status == 422
    assert client.inserted == []
