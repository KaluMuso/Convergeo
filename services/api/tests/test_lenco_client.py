"""Contract tests for the Lenco HTTP client (httpx MockTransport; respx-compatible patterns)."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable
from typing import Any, cast

import httpx
import pytest
from app.core.env_guards import StagingIsolationError
from app.services.payments.base import (
    InitiateCollectionRequest,
    ProviderErrorKind,
    ProviderOutcome,
    QueryStatusRequest,
    ResolveAccountRequest,
    VerifyWebhookRequest,
)
from app.services.payments.lenco.client import LencoClient, LencoStrategy, _build_json_body
from app.services.payments.lenco.config import MAX_IDEMPOTENT_RETRIES
from app.services.payments.lenco.models import (
    LencoBankPayoutRequest,
    LencoClientError,
    LencoCollectionRequest,
    LencoErrorCategory,
    LencoMomoPayoutRequest,
    map_lenco_failure,
)
from app.services.payments.money import ngwee_to_major_str
from app.services.payments.registry import get

BASE_URL = "https://api.lenco.co/access/v2"
TOKEN = "test-lenco-token"

COLLECTION_FIXTURE: dict[str, Any] = {
    "status": True,
    "message": "Collection initiated",
    "data": {
        "id": "11111111-1111-1111-1111-111111111111",
        "initiatedAt": "2026-07-10T10:00:00Z",
        "completedAt": None,
        "amount": "13.00",
        "fee": None,
        "bearer": "merchant",
        "currency": "ZMW",
        "reference": "ord-order-1-attempt-1",
        "lencoReference": "240730001",
        "type": "mobile-money",
        "status": "pay-offline",
        "source": "api",
        "reasonForFailure": None,
        "settlementStatus": None,
        "settlement": None,
        "mobileMoneyDetails": {
            "country": "zm",
            "phone": "0961111111",
            "operator": "mtn",
            "accountName": "Sandbox User",
            "operatorTransactionId": None,
        },
        "bankAccountDetails": None,
        "cardDetails": None,
    },
}

STATUS_FIXTURE: dict[str, Any] = {
    "status": True,
    "message": "ok",
    "data": {
        **COLLECTION_FIXTURE["data"],
        "status": "successful",
        "completedAt": "2026-07-10T10:05:00Z",
        "fee": "0.33",
        "mobileMoneyDetails": {
            **COLLECTION_FIXTURE["data"]["mobileMoneyDetails"],
            "operatorTransactionId": "MM-12345",
        },
    },
}

RESOLVE_FIXTURE: dict[str, Any] = {
    "status": True,
    "message": "resolved",
    "data": {"accountName": "JOHN BANDA"},
}

MOMO_PAYOUT_FIXTURE: dict[str, Any] = {
    "status": True,
    "message": "transfer initiated",
    "data": {
        "id": "22222222-2222-2222-2222-222222222222",
        "amount": "50.00",
        "fee": "2.50",
        "currency": "ZMW",
        "reference": "pay-vendor-42",
        "lencoReference": "240730050",
        "accountId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "status": "pending",
        "reasonForFailure": None,
        "narration": "Vendor payout",
        "creditAccount": {
            "type": "mobile-money",
            "phone": "0961111111",
            "operator": "mtn",
            "accountName": "JOHN BANDA",
        },
    },
}

BANK_PAYOUT_FIXTURE: dict[str, Any] = {
    "status": True,
    "message": "transfer initiated",
    "data": {
        "id": "33333333-3333-3333-3333-333333333333",
        "amount": "200.00",
        "fee": "8.50",
        "currency": "ZMW",
        "reference": "pay-vendor-99",
        "lencoReference": "240730099",
        "accountId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "status": "pending",
        "reasonForFailure": None,
        "narration": None,
        "creditAccount": {
            "type": "bank-account",
            "accountName": "ACME TRADERS LTD",
            "accountNumber": "1234567890",
            "bank": {"id": "bank-zm-1", "name": "Zanaco", "country": "zm"},
        },
    },
}


@pytest.fixture(autouse=True)
def lenco_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LENCO_API_TOKEN", TOKEN)
    monkeypatch.setenv("LENCO_ENV", "production")


def _make_transport(
    handler: Callable[[httpx.Request], httpx.Response],
) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def _route_handler(routes: dict[tuple[str, str], Any]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/access/v2"):
            path = path[len("/access/v2") :]
        key = (request.method.upper(), path)
        if key not in routes:
            return httpx.Response(404, json={"status": False, "message": "not found"})
        spec = routes[key]
        if callable(spec):
            return cast(httpx.Response, spec(request))
        status_code, body = spec
        return httpx.Response(status_code, json=body)

    return handler


@pytest.fixture
def lenco_client() -> LencoClient:
    routes: dict[tuple[str, str], Any] = {
        ("POST", "/collections/mobile-money"): (200, COLLECTION_FIXTURE),
        ("GET", "/collections/status/ord-order-1-attempt-1"): (200, STATUS_FIXTURE),
        ("POST", "/resolve/mobile-money"): (200, RESOLVE_FIXTURE),
        ("POST", "/transfers/mobile-money"): (200, MOMO_PAYOUT_FIXTURE),
        ("POST", "/transfers/bank-account"): (200, BANK_PAYOUT_FIXTURE),
        ("GET", "/transfers/status/pay-vendor-42"): (200, MOMO_PAYOUT_FIXTURE),
    }
    transport = _make_transport(_route_handler(routes))
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    return LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)


@pytest.fixture
def lenco_strategy(lenco_client: LencoClient) -> LencoStrategy:
    return LencoStrategy(lenco_client)


async def test_registry_registers_lenco_strategy() -> None:
    strategy = get("lenco")
    assert isinstance(strategy, LencoStrategy)


@pytest.mark.parametrize(
    ("label", "base_url"),
    [
        ("", "https://api.sandbox.lenco.co/access/v2"),
        ("preview", "https://api.sandbox.lenco.co/access/v2"),
        ("production", "https://api.sandbox.lenco.co/access/v2"),
        ("sandbox", "https://api.lenco.co/access/v2"),
        ("sandbox", "https://sandbox.lenco.co.evil.test/access/v2"),
    ],
)
async def test_staging_bad_provider_config_sends_no_request(
    monkeypatch: pytest.MonkeyPatch, label: str, base_url: str
) -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=COLLECTION_FIXTURE)

    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", label)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=base_url)
    client = LencoClient(http_client=http, token=TOKEN, base_url=base_url)
    with pytest.raises(StagingIsolationError):
        await client.initiate_collection(
            LencoCollectionRequest(
                amount_major="13.00", reference="ord-test", phone="0961111111", operator="mtn"
            )
        )
    assert calls == []
    await http.aclose()


@pytest.mark.parametrize("redirect_status", [307, 308])
async def test_staging_does_not_follow_provider_redirect_with_injected_client(
    monkeypatch: pytest.MonkeyPatch, redirect_status: int
) -> None:
    seen: list[httpx.Request] = []
    sandbox_url = "https://api.sandbox.lenco.co/access/v2"

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "api.sandbox.lenco.co":
            return httpx.Response(
                redirect_status,
                headers={"Location": "https://api.lenco.co/access/v2/collections/mobile-money"},
            )
        return httpx.Response(200, json=COLLECTION_FIXTURE)

    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url=sandbox_url, follow_redirects=True
    )
    client = LencoClient(http_client=http, token=TOKEN, base_url=sandbox_url)
    with pytest.raises(LencoClientError):
        await client.initiate_collection(
            LencoCollectionRequest(
                amount_major="13.00", reference="ord-test", phone="0961111111", operator="mtn"
            )
        )
    assert len(seen) == 1
    assert seen[0].url.host == "api.sandbox.lenco.co"
    assert seen[0].headers["Authorization"] == f"Bearer {TOKEN}"
    await http.aclose()


async def test_production_keeps_injected_client_redirect_behavior(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/collections/mobile-money"):
            return httpx.Response(
                307, headers={"Location": "https://api.lenco.co/access/v2/redirected-collection"}
            )
        return httpx.Response(200, json=COLLECTION_FIXTURE)

    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("LENCO_ENV", "production")
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url=BASE_URL, follow_redirects=True
    )
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)
    result = await client.initiate_collection(
        LencoCollectionRequest(
            amount_major="13.00", reference="ord-test", phone="0961111111", operator="mtn"
        )
    )
    assert result.data is not None
    assert result.data.reference == "ord-order-1-attempt-1"
    assert len(seen) == 2
    await http.aclose()


async def test_collection_contract_request_and_response(lenco_strategy: LencoStrategy) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        captured["raw"] = request.content.decode()
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json=COLLECTION_FIXTURE)

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoStrategy(LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL))

    result = await client.initiate_collection(
        InitiateCollectionRequest(
            reference="ord-order-1-attempt-1",
            amount_ngwee=1300,
            phone="0961111111",
            operator="mtn",
        )
    )

    assert captured["auth"] == f"Bearer {TOKEN}"
    assert f'"amount":{ngwee_to_major_str(1300)}' in captured["raw"]
    assert captured["body"]["reference"] == "ord-order-1-attempt-1"
    assert captured["body"]["operator"] == "mtn"
    assert result.status.value == "pay-offline"
    assert result.amount_major == "13.00"
    assert result.provider_reference == "240730001"


async def test_query_status_contract(lenco_strategy: LencoStrategy) -> None:
    result = await lenco_strategy.query_status(
        QueryStatusRequest(reference="ord-order-1-attempt-1")
    )
    assert result.status == "successful"
    assert result.amount_major == "13.00"
    assert result.provider_reference == "240730001"
    assert result.outcome == ProviderOutcome.SUCCESSFUL
    assert result.requested_reference == "ord-order-1-attempt-1"


async def test_resolve_account_contract(lenco_strategy: LencoStrategy) -> None:
    result = await lenco_strategy.resolve_account(
        ResolveAccountRequest(phone="0961111111", operator="mtn")
    )
    assert result.account_name == "JOHN BANDA"


async def test_momo_payout_contract(lenco_strategy: LencoStrategy) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        captured["raw"] = request.content.decode()
        return httpx.Response(200, json=MOMO_PAYOUT_FIXTURE)

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoStrategy(LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL))

    result = await client.initiate_momo_payout(
        LencoMomoPayoutRequest(
            reference="pay-vendor-42",
            amount_ngwee=5000,
            account_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            phone="0961111111",
            operator="mtn",
            narration="Vendor payout",
        )
    )

    assert f'"amount":{ngwee_to_major_str(5000)}' in captured["raw"]
    assert captured["body"]["accountId"] == "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    assert captured["body"]["phone"] == "0961111111"
    assert result.amount_major == "50.00"
    assert result.status.value == "pending"
    assert result.reference == "pay-vendor-42"
    assert result.debit_account_id == "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    assert result.destination is not None
    assert result.destination["phone"] == "0961111111"


async def test_transfer_status_uses_shared_provider_result(lenco_client: LencoClient) -> None:
    result = await lenco_client.query_transfer_status("pay-vendor-42")

    assert result.outcome == ProviderOutcome.PENDING
    assert result.requested_reference == "pay-vendor-42"
    assert result.reference == "pay-vendor-42"
    assert result.debit_account_id == "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    assert result.destination is not None
    assert result.destination["operator"] == "mtn"


async def test_bank_payout_contract(lenco_strategy: LencoStrategy) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode())
        captured["raw"] = request.content.decode()
        return httpx.Response(200, json=BANK_PAYOUT_FIXTURE)

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoStrategy(LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL))

    result = await client.initiate_bank_payout(
        LencoBankPayoutRequest(
            reference="pay-vendor-99",
            amount_ngwee=20000,
            account_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            account_number="1234567890",
            bank_id="bank-zm-1",
        )
    )

    assert f'"amount":{ngwee_to_major_str(20000)}' in captured["raw"]
    assert captured["body"]["accountNumber"] == "1234567890"
    assert captured["body"]["bankId"] == "bank-zm-1"
    assert result.amount_major == "200.00"


@pytest.mark.parametrize(
    ("error_code", "message", "reason", "expected"),
    [
        ("02", "Insufficient funds", None, LencoErrorCategory.INSUFFICIENT),
        ("12", "Invalid mobile number", None, LencoErrorCategory.INVALID_NUMBER),
        ("09", "Auth denied", None, LencoErrorCategory.DECLINED),
        (None, "request timeout", None, LencoErrorCategory.TIMEOUT),
        (None, "Payment declined by operator", None, LencoErrorCategory.DECLINED),
        (None, "failed", "insufficient funds on wallet", LencoErrorCategory.INSUFFICIENT),
        (None, "failed", "invalid mobile number", LencoErrorCategory.INVALID_NUMBER),
    ],
)
def test_error_taxonomy_mapping(
    error_code: str | None,
    message: str | None,
    reason: str | None,
    expected: LencoErrorCategory,
) -> None:
    assert (
        map_lenco_failure(
            error_code=error_code,
            message=message,
            reason_for_failure=reason,
        )
        == expected
    )


async def test_collection_post_is_not_retried_on_server_error() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500, json={"status": False, "message": "server error"})

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    with pytest.raises(LencoClientError):
        await client.initiate_collection(
            LencoCollectionRequest(
                amount_major="10.00",
                reference="ord-retry-post-1",
                phone="0961111111",
                operator="mtn",
            )
        )

    assert attempts == 1


async def test_status_get_is_retried_on_server_error() -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < MAX_IDEMPOTENT_RETRIES:
            return httpx.Response(500, json={"status": False, "message": "server error"})
        return httpx.Response(200, json=STATUS_FIXTURE)

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    response = await client.query_collection_status("ord-order-1-attempt-1")
    assert response.outcome == ProviderOutcome.SUCCESSFUL
    assert response.status == "successful"
    assert attempts == MAX_IDEMPOTENT_RETRIES


async def test_zamtel_collection_blocked_without_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LENCO_ENABLE_ZAMTEL_COLLECTIONS", raising=False)
    client = LencoStrategy()

    with pytest.raises(LencoClientError) as exc_info:
        await client.initiate_collection(
            InitiateCollectionRequest(
                reference="ord-zamtel-1",
                amount_ngwee=1000,
                phone="0951111111",
                operator="zamtel",
            )
        )

    assert exc_info.value.category == LencoErrorCategory.PROVIDER_ERROR


async def test_zamtel_collection_allowed_with_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LENCO_ENABLE_ZAMTEL_COLLECTIONS", "true")

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert body["operator"] == "zamtel"
        return httpx.Response(200, json=COLLECTION_FIXTURE)

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoStrategy(LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL))

    await client.initiate_collection(
        InitiateCollectionRequest(
            reference="ord-zamtel-2",
            amount_ngwee=1000,
            phone="0951111111",
            operator="zamtel",
        )
    )


def test_build_json_body_embeds_amount_as_json_number_literal() -> None:
    body = _build_json_body({"amount": "1234.56", "reference": "ord-1"})
    assert '"amount":1234.56' in body
    parsed = json.loads(body)
    assert parsed["amount"] == 1234.56
    assert parsed["reference"] == "ord-1"


def test_verify_webhook_signature() -> None:
    raw_body = b'{"event":"collection.successful","data":{"id":"evt-1"}}'
    signing_key = hashlib.sha256(TOKEN.encode("utf-8")).hexdigest().encode("utf-8")
    signature = hmac.new(signing_key, raw_body, hashlib.sha512).hexdigest()

    client = LencoClient(token=TOKEN, base_url=BASE_URL)
    assert client.verify_webhook_signature(raw_body=raw_body, signature=signature) is True
    assert client.verify_webhook_signature(raw_body=raw_body, signature="deadbeef") is False


async def test_verify_webhook_strategy_extracts_event_id() -> None:
    raw_body = b'{"event":"collection.successful","data":{"id":"evt-abc-123"}}'
    signing_key = hashlib.sha256(TOKEN.encode("utf-8")).hexdigest().encode("utf-8")
    signature = hmac.new(signing_key, raw_body, hashlib.sha512).hexdigest()

    client = LencoStrategy(LencoClient(token=TOKEN, base_url=BASE_URL))
    result = await client.verify_webhook(
        VerifyWebhookRequest(raw_body=raw_body, signature=signature)
    )
    assert result.valid is True
    assert result.event_id == "evt-abc-123"


async def test_insufficient_funds_error_from_api_envelope() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"status": False, "message": "Insufficient funds", "errorCode": "02"},
        )

    transport = _make_transport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    with pytest.raises(LencoClientError) as exc_info:
        await client.query_collection_status("ord-insufficient-1")

    assert exc_info.value.category == LencoErrorCategory.INSUFFICIENT


async def test_http_200_failed_collection_is_authoritative_result() -> None:
    failed = {
        **STATUS_FIXTURE,
        "message": "collection failed",
        "data": {
            **STATUS_FIXTURE["data"],
            "status": "failed",
            "reasonForFailure": "customer declined",
        },
    }
    http = httpx.AsyncClient(
        transport=_make_transport(lambda _request: httpx.Response(200, json=failed)),
        base_url=BASE_URL,
    )
    strategy = LencoStrategy(LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL))

    result = await strategy.query_status(QueryStatusRequest(reference="ord-order-1-attempt-1"))

    assert result.outcome == ProviderOutcome.FAILED
    assert result.status == "failed"
    assert result.failure_reason == "customer declined"
    assert result.reference == "ord-order-1-attempt-1"


@pytest.mark.parametrize("status_code", [200, 404])
async def test_reference_not_found_is_authoritative_result(status_code: int) -> None:
    body = {
        "status": False,
        "message": "reference not found",
        "data": None,
        "errorCode": "11",
    }
    http = httpx.AsyncClient(
        transport=_make_transport(lambda _request: httpx.Response(status_code, json=body)),
        base_url=BASE_URL,
    )
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    result = await client.query_transfer_status("pay-vendor-missing")

    assert result.outcome == ProviderOutcome.NOT_FOUND
    assert result.requested_reference == "pay-vendor-missing"
    assert result.reference is None
    assert result.amount_major is None
    assert result.provider_reference is None


async def test_malformed_status_is_invalid_observation_with_reference() -> None:
    http = httpx.AsyncClient(
        transport=_make_transport(lambda _request: httpx.Response(200, content=b"not-json")),
        base_url=BASE_URL,
    )
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    with pytest.raises(LencoClientError) as exc_info:
        await client.query_collection_status("ord-malformed-1")

    assert exc_info.value.kind == ProviderErrorKind.INVALID_OBSERVATION
    assert exc_info.value.reference == "ord-malformed-1"
    assert exc_info.value.observation_uncertain is True


async def test_auth_error_is_distinct_and_retains_reference() -> None:
    http = httpx.AsyncClient(
        transport=_make_transport(
            lambda _request: httpx.Response(
                401,
                json={"status": False, "message": "invalid token", "errorCode": "09"},
            )
        ),
        base_url=BASE_URL,
    )
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    with pytest.raises(LencoClientError) as exc_info:
        await client.query_transfer_status("pay-auth-1")

    assert exc_info.value.kind == ProviderErrorKind.AUTHENTICATION
    assert exc_info.value.reference == "pay-auth-1"


async def test_payout_timeout_retains_reference_and_possible_acceptance() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("response lost", request=request)

    http = httpx.AsyncClient(
        transport=_make_transport(timeout),
        base_url=BASE_URL,
    )
    client = LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)

    with pytest.raises(LencoClientError) as exc_info:
        await client.initiate_momo_payout(
            LencoMomoPayoutRequest(
                reference="pay-timeout-1",
                amount_ngwee=5000,
                account_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                phone="0961111111",
                operator="mtn",
            )
        )

    assert exc_info.value.kind == ProviderErrorKind.TRANSPORT
    assert exc_info.value.reference == "pay-timeout-1"
    assert exc_info.value.observation_uncertain is True
    assert exc_info.value.dispatch_may_have_succeeded is True


def _rejected_payout_request() -> LencoMomoPayoutRequest:
    return LencoMomoPayoutRequest(
        reference="pay-0b1c2d3e-4f50-bad-1",
        amount_ngwee=5000,
        account_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        phone="0961111111",
        operator="mtn",
    )


# --- Unknown-field tolerance (sandbox transfer reply carried extra fields) ---


def _realistic_transfer_reply(**data_overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "44444444-4444-4444-4444-444444444444",
        "amount": "178.00",
        "fee": "0.00",
        "currency": "ZMW",
        "reference": "rfd-test-0001",
        "lencoReference": "260100001",
        "accountId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "status": "pending",
        "reasonForFailure": None,
        "narration": "Refund",
        "creditAccount": {"type": "mobile-money", "phone": "0961111111", "operator": "mtn"},
        # Fields Lenco returns that our model does not declare:
        "initiatedAt": "2026-11-30T04:58:00Z",
        "completedAt": None,
        "extraData": {"note": "unmodelled"},
        "source": "api",
    }
    data.update(data_overrides)
    return {"status": True, "success": True, "message": "Transfer initiated", "data": data}


def _payout_request(reference: str = "rfd-test-0001") -> LencoMomoPayoutRequest:
    return LencoMomoPayoutRequest(
        reference=reference,
        amount_ngwee=17800,
        account_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        phone="0961111111",
        operator="mtn",
    )


def _client_returning(status: int, payload: dict[str, Any]) -> LencoClient:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload)

    http = httpx.AsyncClient(transport=_make_transport(handler), base_url=BASE_URL)
    return LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)


async def test_payout_400_logs_redacted_error_body_through_json_formatter(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.logging import JsonFormatter

    client = _client_returning(
        400,
        {
            "status": False,
            "message": "accountId is invalid for phone (096) 111.1111, otp 123456, "
            "Account name John Banda",
            "errorCode": "03",
            "data": {
                "owner": "someone@example.test",
                "key": "test-not-a-real-token-000",
                "errors": {"accountId": "bad"},
            },
        },
    )

    with caplog.at_level("INFO"), pytest.raises(LencoClientError):
        await client.initiate_momo_payout(_rejected_payout_request())

    records = [r for r in caplog.records if "lenco_request_rejected" in r.getMessage()]
    assert len(records) == 1
    line = JsonFormatter().format(records[0])
    payload = json.loads(line)
    assert payload["status_code"] == 400
    assert payload["method"] == "POST"
    msg = payload["message"]
    assert "status=400" in msg
    assert "code=03" in msg
    # the raw reference and path survive intact for correlation
    assert "pay-0b1c2d3e-4f50-bad-1" in msg
    assert "accountId is invalid" in msg
    for leaked in ("0961111111", "111.1111", "123456", "John", "Banda", "someone@example.test"):
        assert leaked not in msg
    assert "test-not-a-real-token" not in msg


async def test_not_found_is_logged_at_info_not_warning(caplog: pytest.LogCaptureFixture) -> None:
    client = _client_returning(404, {"status": False, "message": "not found", "errorCode": "11"})

    with caplog.at_level("INFO"):
        await client.query_transfer_status("pay-missing-1")

    records = [r for r in caplog.records if "lenco_request_rejected" in r.getMessage()]
    assert records
    assert all(r.levelname == "INFO" for r in records)


def test_redact_lenco_error_body_truncates_and_ignores_unlisted_fields() -> None:
    from app.services.payments.lenco.client import redact_lenco_error_body

    out = redact_lenco_error_body({"message": "x" * 2000, "secret": "do-not-log-this-value"})
    assert len(out) <= 400
    assert "do-not-log" not in out


def _client_for(body: dict[str, Any]) -> LencoClient:
    http = httpx.AsyncClient(
        transport=_make_transport(lambda _request: httpx.Response(200, json=body)),
        base_url=BASE_URL,
    )
    return LencoClient(http_client=http, token=TOKEN, base_url=BASE_URL)


async def test_transfer_reply_with_unknown_fields_parses() -> None:
    client = _client_for(_realistic_transfer_reply())

    response = await client.initiate_momo_payout(_payout_request())

    assert response.data is not None
    assert response.data.reference == "rfd-test-0001"
    assert response.data.status == "pending"
    assert response.data.amount == "178.00"
    assert response.data.id == "44444444-4444-4444-4444-444444444444"


async def test_transfer_status_reply_with_unknown_fields_parses() -> None:
    client = _client_for(_realistic_transfer_reply(status="successful"))

    result = await client.query_transfer_status("rfd-test-0001")

    assert result.outcome == ProviderOutcome.SUCCESSFUL
    assert result.reference == "rfd-test-0001"


async def test_collection_status_reply_with_unknown_fields_parses() -> None:
    body = json.loads(json.dumps(COLLECTION_FIXTURE))
    body["success"] = True
    body["data"]["extraData"] = {"x": 1}
    body["data"]["mobileMoneyDetails"]["newField"] = "y"
    client = _client_for(body)

    result = await client.query_collection_status("ord-order-1-attempt-1")

    assert result.reference == "ord-order-1-attempt-1"


@pytest.mark.parametrize("missing", ["status", "reference", "amount", "id", "currency"])
async def test_transfer_reply_missing_required_field_still_fails(missing: str) -> None:
    body = _realistic_transfer_reply()
    del body["data"][missing]
    client = _client_for(body)

    with pytest.raises(ValueError):
        await client.initiate_momo_payout(_payout_request())


async def test_transfer_reply_unknown_status_still_fails() -> None:
    client = _client_for(_realistic_transfer_reply(status="mystery"))

    with pytest.raises(ValueError):
        await client.initiate_momo_payout(_payout_request())


async def test_transfer_status_unknown_status_is_invalid_observation() -> None:
    client = _client_for(_realistic_transfer_reply(status="mystery"))

    with pytest.raises(LencoClientError) as exc_info:
        await client.query_transfer_status("rfd-test-0001")

    assert exc_info.value.kind == ProviderErrorKind.INVALID_OBSERVATION
    assert exc_info.value.observation_uncertain is True


async def test_transfer_status_missing_reference_is_invalid_observation() -> None:
    body = _realistic_transfer_reply()
    del body["data"]["reference"]
    client = _client_for(body)

    with pytest.raises(LencoClientError) as exc_info:
        await client.query_transfer_status("rfd-test-0001")

    assert exc_info.value.kind == ProviderErrorKind.INVALID_OBSERVATION


def test_request_models_still_forbid_unknown_fields() -> None:
    with pytest.raises(ValueError):
        LencoMomoPayoutRequest(
            reference="rfd-test-0001",
            amount_ngwee=100,
            account_id="a",
            phone="0961111111",
            operator="mtn",
            bogus="x",  # type: ignore[call-arg]
        )
