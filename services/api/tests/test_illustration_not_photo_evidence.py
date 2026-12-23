"""AI illustrations are not photo evidence and never become shared product photos."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.services.listings.class_rules import count_listing_images
from app.services.vendor_plans.canonical_photos import seed_canonical_images_from_listings

REAL = "listings/v1/photo1"
ILLUS = "listings/v1/illustration/ai_s_0"


class Q:
    def __init__(self, db: Any, name: str) -> None:
        self.db, self.name, self.mode, self.payload = db, name, "select", None

    def __getattr__(self, _n: str) -> Any:
        return lambda *_a, **_k: self

    def insert(self, payload: Any) -> Q:
        self.mode, self.payload = "insert", payload
        return self

    def execute(self) -> SimpleNamespace:
        if self.mode == "insert":
            self.db.inserted.extend(self.payload)
            return SimpleNamespace(data=self.payload)
        return SimpleNamespace(data=list(self.db.tables.get(self.name, [])))


class Db:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self.tables = tables
        self.inserted: list[Any] = []

    def table(self, name: str) -> Q:
        return Q(self, name)


def test_illustration_does_not_count_as_photo_evidence() -> None:
    db = Db(
        {
            "listing_images": [
                {"id": "1", "cloudinary_public_id": REAL},
                {"id": "2", "cloudinary_public_id": ILLUS},
            ]
        }
    )
    assert count_listing_images(db, "l1") == 1


def test_illustration_alone_is_zero_evidence() -> None:
    db = Db({"listing_images": [{"id": "2", "cloudinary_public_id": ILLUS}]})
    assert count_listing_images(db, "l1") == 0


def test_canonical_seed_skips_illustrations() -> None:
    db = Db(
        {
            "product_images": [],
            "vendor_listings": [{"id": "l1", "created_at": "2026-01-01"}],
            "listing_images": [
                {"id": "1", "listing_id": "l1", "cloudinary_public_id": REAL, "position": 1},
                {"id": "2", "listing_id": "l1", "cloudinary_public_id": ILLUS, "position": 2},
            ],
        }
    )
    seed_canonical_images_from_listings(db, "p1")
    assert [r["cloudinary_public_id"] for r in db.inserted] == [REAL]
