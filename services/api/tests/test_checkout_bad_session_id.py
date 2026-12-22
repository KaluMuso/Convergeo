from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.routers.checkout import _fetch_checkout_group


@pytest.mark.parametrize("bad_id", ["None", "null", "undefined", "", "not-a-uuid"])
def test_malformed_session_id_is_404_and_never_reaches_the_database(bad_id: str) -> None:
    service = MagicMock()
    with pytest.raises(AppError) as exc:
        _fetch_checkout_group(service, bad_id, "customer")
    assert exc.value.code == "checkout.session_not_found"
    assert exc.value.http_status == 404
    service.client.table.assert_not_called()
