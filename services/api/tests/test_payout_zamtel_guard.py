"""Zamtel payout guard: the KYC-fallback destination must not bypass payout_zamtel_enabled."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from app.errors import AppError
from app.services.payouts.execution import execute_vendor_payout
from tests import test_payouts as _tp
from tests.test_payouts import VENDOR_ID, FakeServiceClient, FakeSupabaseClient, FakeTable

# Reuse the payout test fixtures (assignment avoids F811 on fixture parameters).
fake_client = _tp.fake_client
service_client = _tp.service_client
_shim_reserve_payout_row = _tp._shim_reserve_payout_row
_enable_payouts_for_execution_tests = _tp._enable_payouts_for_execution_tests

pytestmark = pytest.mark.asyncio


def _set_kyc_phone(fake: FakeSupabaseClient, phone: str, operator: str) -> None:
    fake.tables["kyc_records"].rows[0]["momo_name_match"]["phone"] = phone
    fake.tables["kyc_records"].rows[0]["momo_name_match"]["operator"] = operator


def _flag(fake: FakeSupabaseClient, enabled: bool) -> None:
    table = FakeTable()
    table.rows.append({"flag": "payout_zamtel_enabled", "enabled": enabled})
    fake.tables["feature_flags"] = table


async def _run(service_client: FakeServiceClient, momo: AsyncMock) -> Any:
    with patch(
        "app.services.payouts.eligibility.vendor_payable_balance_ngwee",
        return_value=-100_000,
    ):
        return await execute_vendor_payout(
            service_client,
            vendor_id=VENDOR_ID,
            amount_ngwee=25_000,
            resolve_account=AsyncMock(),
            initiate_momo_payout=momo,
            initiate_bank_payout=AsyncMock(),
            skip_velocity=True,
        )


@pytest.mark.parametrize(
    ("phone", "operator"),
    [
        ("0951111111", "zamtel"),
        ("0751111111", "zamtel"),
        ("0551111111", "zamtel"),  # prefix 55 stays treated as Zamtel (unconfirmed)
        ("0551111111", "mtn"),  # declared rail must not hide a Zamtel prefix
    ],
)
async def test_kyc_fallback_zamtel_refused_when_flag_off(
    service_client: FakeServiceClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    phone: str,
    operator: str,
) -> None:
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "lenco-acct-1")
    _set_kyc_phone(fake_client, phone, operator)
    momo = AsyncMock()
    with pytest.raises(AppError) as exc:
        await _run(service_client, momo)
    assert exc.value.code == "payout.zamtel_unavailable"
    momo.assert_not_called()
    assert fake_client.tables["payouts"].rows == []


async def test_kyc_fallback_zamtel_refused_when_flag_row_false(
    service_client: FakeServiceClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "lenco-acct-1")
    _set_kyc_phone(fake_client, "0951111111", "zamtel")
    _flag(fake_client, False)
    momo = AsyncMock()
    with pytest.raises(AppError) as exc:
        await _run(service_client, momo)
    assert exc.value.code == "payout.zamtel_unavailable"
    momo.assert_not_called()


async def test_vendor_payout_msisdn_zamtel_refused_when_flag_off(
    service_client: FakeServiceClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "lenco-acct-1")
    fake_client.tables["vendors"].rows[0].update(
        {"payout_msisdn": "0951111111", "payout_rail": "mtn"}
    )
    momo = AsyncMock()
    with pytest.raises(AppError) as exc:
        await _run(service_client, momo)
    assert exc.value.code == "payout.zamtel_unavailable"
    momo.assert_not_called()


async def test_non_zamtel_kyc_number_still_passes_the_guard(
    service_client: FakeServiceClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LENCO_ACCOUNT_ID", "lenco-acct-1")
    from app.services.payments.base import ResolveAccountResult

    momo = AsyncMock()
    with patch(
        "app.services.payouts.eligibility.vendor_payable_balance_ngwee",
        return_value=-100_000,
    ):
        result = await execute_vendor_payout(
            service_client,
            vendor_id=VENDOR_ID,
            amount_ngwee=25_000,
            resolve_account=AsyncMock(
                return_value=ResolveAccountResult(account_name="Someone Else", raw={})
            ),
            initiate_momo_payout=momo,
            initiate_bank_payout=AsyncMock(),
            skip_velocity=True,
        )
    assert result.outcome.value != "refused"  # reached resolve (held on name mismatch)
    momo.assert_not_called()


async def test_zamtel_allowed_through_guard_when_flag_on(
    service_client: FakeServiceClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.payouts.execution import assert_payout_destination_supported
    from app.services.payouts.resolve_check import load_vendor_payout_profile

    _set_kyc_phone(fake_client, "0951111111", "zamtel")
    _flag(fake_client, True)
    profile = load_vendor_payout_profile(service_client, VENDOR_ID)
    assert_payout_destination_supported(service_client, profile)  # no raise
