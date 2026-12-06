"""Supabase email OTPs are 6-8 digits (prod sends 8); request schemas must not pin 6."""

from __future__ import annotations

import pytest
from app.routers.privacy import DeleteAccountRequest
from app.routers.vendor_payouts import PayoutMethodChangeRequest
from pydantic import ValidationError


def _payout(otp: str) -> PayoutMethodChangeRequest:
    return PayoutMethodChangeRequest(payout_msisdn="0761359005", payout_rail="mtn", otp=otp)


def _delete(otp: str) -> DeleteAccountRequest:
    return DeleteAccountRequest(confirmation_phrase="DELETE MY ACCOUNT", otp=otp)


@pytest.mark.parametrize("otp", ["123456", "1234567", "12345678"])
def test_accepts_6_to_8_digits(otp: str) -> None:
    assert _payout(otp).otp == otp
    assert _delete(otp).otp == otp


@pytest.mark.parametrize("otp", ["12345", "123456789", "1234567a", "12 45678"])
def test_rejects_out_of_range_or_non_digit(otp: str) -> None:
    with pytest.raises(ValidationError):
        _payout(otp)
    with pytest.raises(ValidationError):
        _delete(otp)
