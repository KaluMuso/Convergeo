"""Admin COD handover board uses settlement-aware collect amounts."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.routers.admin_boards_cod_handover import cod_handover_board


class _FakeQuery:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        return self

    def gt(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        return self

    def in_(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        return self

    def order(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        return self

    def limit(self, *_args: Any, **_kwargs: Any) -> _FakeQuery:
        return self

    def execute(self) -> MagicMock:
        response = MagicMock()
        response.data = self._rows
        return response


class _FakeClient:
    def __init__(self, *, dispatches: list[dict[str, Any]], vendors: list[dict[str, Any]]) -> None:
        self._dispatches = dispatches
        self._vendors = vendors

    def table(self, name: str) -> _FakeQuery:
        if name == "dispatch_requests":
            return _FakeQuery(self._dispatches)
        if name == "vendors":
            return _FakeQuery(self._vendors)
        raise AssertionError(f"unexpected table {name!r}")


def _service(
    *,
    dispatch_id: str,
    order_id: str,
    cod_snapshot_ngwee: int,
    vendor_id: str = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
) -> MagicMock:
    service = MagicMock()
    service.client = _FakeClient(
        dispatches=[
            {
                "id": dispatch_id,
                "order_id": order_id,
                "status": "picked_up",
                "cod_amount_ngwee": cod_snapshot_ngwee,
                "requested_at": "2026-12-20T10:00:00+00:00",
                "orders": {
                    "id": order_id,
                    "status": "shipped",
                    "vendor_id": vendor_id,
                    "cod": True,
                },
            }
        ],
        vendors=[{"id": vendor_id, "display_name": "Pilot Shop"}],
    )
    return service


COD_SNAPSHOT = 45_000


def test_board_shows_settlement_aware_collect_not_raw_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Door-paid dispatch: snapshot is still positive but rider cash due is 0."""
    dispatch_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())

    def fake_collect(d_id: str) -> int:
        assert d_id == dispatch_id
        return 0

    monkeypatch.setattr(
        "app.routers.admin_boards_cod_handover._collect_ngwee",
        fake_collect,
    )
    service = _service(dispatch_id=dispatch_id, order_id=order_id, cod_snapshot_ngwee=COD_SNAPSHOT)
    out = cod_handover_board(service)
    assert len(out.items) == 1
    assert out.items[0].cod_amount_ngwee == 0


def test_board_shows_snapshot_when_cash_still_due(monkeypatch: pytest.MonkeyPatch) -> None:
    dispatch_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    monkeypatch.setattr(
        "app.routers.admin_boards_cod_handover._collect_ngwee",
        lambda d_id: COD_SNAPSHOT if d_id == dispatch_id else 0,
    )
    service = _service(dispatch_id=dispatch_id, order_id=order_id, cod_snapshot_ngwee=COD_SNAPSHOT)
    out = cod_handover_board(service)
    assert out.items[0].cod_amount_ngwee == COD_SNAPSHOT


def test_board_says_so_when_more_than_one_page_is_waiting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A silent cut-off could hide a rider who owes cash: has_more must be true."""
    monkeypatch.setattr(
        "app.routers.admin_boards_cod_handover._collect_ngwee", lambda _d: COD_SNAPSHOT
    )
    vendor_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    rows = []
    for _ in range(26):
        order_id = str(uuid.uuid4())
        rows.append(
            {
                "id": str(uuid.uuid4()),
                "order_id": order_id,
                "status": "accepted",
                "cod_amount_ngwee": COD_SNAPSHOT,
                "requested_at": "2026-12-20T10:00:00+00:00",
                "orders": {
                    "id": order_id,
                    "status": "shipped",
                    "vendor_id": vendor_id,
                    "cod": True,
                },
            }
        )
    service = MagicMock()
    service.client = _FakeClient(
        dispatches=rows, vendors=[{"id": vendor_id, "display_name": "Pilot Shop"}]
    )
    out = cod_handover_board(service)
    assert len(out.items) == 25
    assert out.has_more is True


def test_board_has_more_false_for_a_single_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.routers.admin_boards_cod_handover._collect_ngwee", lambda _d: COD_SNAPSHOT
    )
    out = cod_handover_board(
        _service(
            dispatch_id=str(uuid.uuid4()),
            order_id=str(uuid.uuid4()),
            cod_snapshot_ngwee=COD_SNAPSHOT,
        )
    )
    assert out.has_more is False
