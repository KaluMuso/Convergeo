"""Wholesale discovery visibility (D36) — not cart pricing."""

from __future__ import annotations

import pytest
from app.errors import AppError
from app.routers import catalog as catalog_router
from app.services.business.access import BusinessAccess
from app.services.business.wholesale_visibility import require_wholesale_feed_access


def test_wholesale_feed_requires_verified_buyer() -> None:
    with pytest.raises(AppError) as excinfo:
        require_wholesale_feed_access(BusinessAccess(user_id="u", status="pending", eligible=False))
    assert excinfo.value.http_status == 403


def test_verified_buyer_passes_wholesale_feed_gate() -> None:
    require_wholesale_feed_access(
        BusinessAccess(user_id="u", status="verified", eligible=True)
    )


def test_list_wholesale_exported_on_catalog_router() -> None:
    assert hasattr(catalog_router, "list_wholesale_supplies")