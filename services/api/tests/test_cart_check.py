from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_cart_check_flag_off_returns_404(client: TestClient) -> None:
    with patch("app.routers.cart.flag_enabled", return_value=False):
        response = client.get("/cart/check")
    assert response.status_code == 404


def test_cart_check_empty_when_unminted_guest(client: TestClient) -> None:
    with patch("app.routers.cart.flag_enabled", return_value=True):
        response = client.get("/cart/check")
    assert response.status_code == 200
    assert response.json() == {"lines": []}