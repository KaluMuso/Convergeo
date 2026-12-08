"""Admins can fix a catalog product's text (vendors cannot)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from app.errors import AppError
from app.routers.admin_products import CanonicalDetailsPatch, patch_canonical_product_details
from pydantic import ValidationError
from tests.test_admin_canonical_moderation import CATEGORY_ID, PRODUCT_ID, FakeTable

ADMIN = SimpleNamespace(id="11111111-1111-1111-1111-111111111111")


def _client(status: str = "active") -> SimpleNamespace:
    table = FakeTable()
    table.rows.append(
        {
            "id": PRODUCT_ID,
            "name": "A4 Copy Paper Ream",
            "slug": "a4-paper-ream",
            "brand": None,
            "description": "Wrong text",
            "category_id": CATEGORY_ID,
            "status": status,
            "aliases": [],
            "merged_into_id": None,
        }
    )
    return SimpleNamespace(client=SimpleNamespace(table=lambda _name: table), table=table)


def test_admin_fixes_description_and_audits_it() -> None:
    service = _client()
    recorder = MagicMock()
    result = patch_canonical_product_details(
        UUID(PRODUCT_ID),
        CanonicalDetailsPatch(description="  80gsm A4 paper, 500 sheets.  ", brand="Typek"),
        ADMIN,  # type: ignore[arg-type]
        service,  # type: ignore[arg-type]
        recorder,
    )
    assert result.description == "80gsm A4 paper, 500 sheets."
    assert result.brand == "Typek"
    assert service.table.rows[0]["slug"] == "a4-paper-ream"  # slug never changes
    action = recorder.record.call_args.kwargs
    assert action["action"] == "admin.products.canonical.details"
    assert action["before"] == {"description": "Wrong text", "brand": None}


def test_merged_product_cannot_be_edited() -> None:
    with pytest.raises(AppError) as exc:
        patch_canonical_product_details(
            UUID(PRODUCT_ID),
            CanonicalDetailsPatch(description="x"),
            ADMIN,  # type: ignore[arg-type]
            _client("merged"),  # type: ignore[arg-type]
            MagicMock(),
        )
    assert exc.value.http_status == 409


@pytest.mark.parametrize(
    "payload", [{}, {"name": None}, {"name": "x"}, {"name": "   "}, {"name": " a "}]
)
def test_empty_or_invalid_patch_is_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        CanonicalDetailsPatch(**payload)
