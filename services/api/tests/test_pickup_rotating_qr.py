"""Rotating pickup QR: freshness window, signature, static tokens rejected (no DB)."""

from __future__ import annotations

import pytest
from app.errors import AppError
from app.services.pickup import verify as verify_mod
from app.services.pickup.tokens import (
    QR_MAX_AGE_SECONDS,
    parse_rotating_pickup_qr_token,
    sign_pickup_qr_token,
    sign_rotating_pickup_qr_token,
)

ORDER = "11111111-1111-1111-1111-111111111111"
VENDOR = "22222222-2222-2222-2222-222222222222"
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-signing-secret")


def _tok(issued_at: int = NOW, version: int = 1) -> str:
    return sign_rotating_pickup_qr_token(
        order_id=ORDER, vendor_id=VENDOR, version=version, issued_at=issued_at
    )


def test_fresh_token_verifies() -> None:
    p = parse_rotating_pickup_qr_token(_tok(), now=NOW + 30)
    assert (p.order_id, p.vendor_id, p.version) == (ORDER, VENDOR, 1)


def test_token_expires_after_window() -> None:
    parse_rotating_pickup_qr_token(_tok(), now=NOW + QR_MAX_AGE_SECONDS)
    with pytest.raises(ValueError, match="expired"):
        parse_rotating_pickup_qr_token(_tok(), now=NOW + QR_MAX_AGE_SECONDS + 1)


def test_future_dated_token_rejected() -> None:
    with pytest.raises(ValueError, match="expired"):
        parse_rotating_pickup_qr_token(_tok(issued_at=NOW + 600), now=NOW)


def test_static_token_rejected() -> None:
    static = sign_pickup_qr_token(order_id=ORDER, vendor_id=VENDOR, nonce="n", version=1)
    with pytest.raises(ValueError, match="Static"):
        parse_rotating_pickup_qr_token(static, now=NOW)


def test_tampered_token_rejected() -> None:
    tok = _tok()
    bad = tok[:-4] + ("AAAA" if not tok.endswith("AAAA") else "BBBB")
    with pytest.raises(ValueError):
        parse_rotating_pickup_qr_token(bad, now=NOW)


def test_verify_by_qr_maps_expired_to_stale_409() -> None:
    old = _tok(issued_at=1)
    with pytest.raises(AppError) as exc:
        verify_mod.verify_pickup_by_qr(qr_token=old, vendor_id=VENDOR, actor_id="a")
    assert exc.value.code == "pickup_token_stale"
    assert exc.value.http_status == 409


def test_verify_by_qr_rejects_static_token() -> None:
    static = sign_pickup_qr_token(order_id=ORDER, vendor_id=VENDOR, nonce="n", version=1)
    with pytest.raises(AppError) as exc:
        verify_mod.verify_pickup_by_qr(qr_token=static, vendor_id=VENDOR, actor_id="a")
    assert exc.value.code == "pickup_token_stale"


class _Resp:
    def __init__(self, data: object) -> None:
        self.data = data


class _Tbl:
    def __init__(self, row: dict[str, object]) -> None:
        self._row = row

    def select(self, *_a: object) -> _Tbl:
        return self

    def eq(self, *_a: object) -> _Tbl:
        return self

    def maybe_single(self) -> _Tbl:
        return self

    def execute(self) -> _Resp:
        return _Resp(self._row)


class _Client:
    def __init__(self, orders: dict[str, object]) -> None:
        self._orders = orders

    @property
    def client(self) -> _Client:
        return self

    def table(self, name: str) -> _Tbl:
        return _Tbl(self._orders if name == "orders" else {"display_name": "Mwila Banda"})


def test_buyer_name_shown_for_normal_order_hidden_for_gift() -> None:
    from app.routers.pickup_verify import _buyer_name

    normal = _Client({"customer_id": "c", "is_gift": False})
    gift = _Client({"customer_id": "c", "is_gift": True})
    assert _buyer_name(normal, "o") == "Mwila Banda"  # type: ignore[arg-type]
    assert _buyer_name(gift, "o") is None  # type: ignore[arg-type]
