"""qa-1 #1194: operator refunds go only to the verified destination.

Admin refund execute, admin dispute decide and dispute resolve used to send money to
whatever ``customer_momo`` the request carried. They now resolve the destination
server-side (paying Mobile Money number, else SMS-confirmed phone) and a request
number can only confirm it, never redirect it. Pure unit tests: no DB, no network.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.escrow.release import ReleaseResult
from app.services.identity import AuthLookupError
from app.services.refunds import destination as dest_mod
from app.services.refunds.destination import resolve_operator_refund_destination

ORDER_ID = str(uuid.uuid4())
CUSTOMER_ID = str(uuid.uuid4())
PAID_BY = ("+260971234567", "airtel")


class _Resp:
    def __init__(self, data: Any) -> None:
        self.data = data


class _Query:
    def __init__(self, data: Any) -> None:
        self._data = data

    def __getattr__(self, _name: str) -> Any:
        return lambda *_a, **_k: self

    def execute(self) -> _Resp:
        return _Resp(self._data)


class _Client:
    def __init__(self, order_row: Any) -> None:
        self._order_row = order_row

    def table(self, name: str) -> _Query:
        assert name == "orders"
        return _Query(self._order_row)


class _Service:
    def __init__(self, order_row: Any = None) -> None:
        self.client = _Client(order_row if order_row is not None else {"customer_id": CUSTOMER_ID})


def _patch_loader(result: Any) -> Any:
    loader = (
        MagicMock(side_effect=result)
        if isinstance(result, Exception)
        else MagicMock(return_value=result)
    )
    return patch("app.services.events.refund_jobs.load_customer_refund_destination", loader)


def test_returns_paying_number_when_request_has_none() -> None:
    with _patch_loader(PAID_BY) as loader:
        got = resolve_operator_refund_destination(
            _Service(), order_id=ORDER_ID, requested_momo=None
        )
    assert got == PAID_BY
    assert loader.call_args.kwargs == {"order_id": ORDER_ID, "customer_id": CUSTOMER_ID}


@pytest.mark.parametrize("typed", ["+260971234567", "260971234567", "0971234567", "971 234 567"])
def test_same_number_in_any_local_format_is_accepted(typed: str) -> None:
    with _patch_loader(PAID_BY):
        got = resolve_operator_refund_destination(
            _Service(), order_id=ORDER_ID, requested_momo=typed
        )
    assert got == PAID_BY


def test_different_number_is_refused_and_never_used() -> None:
    with _patch_loader(PAID_BY), pytest.raises(AppError) as exc:
        resolve_operator_refund_destination(
            _Service(), order_id=ORDER_ID, requested_momo="0761111111"
        )
    assert exc.value.code == "refund.destination_mismatch"
    assert exc.value.http_status == 422
    # Only the last three digits of the verified number are shown to the operator.
    assert exc.value.details == {"expected_number_ending": "…567"}


def test_no_verified_number_parks_card_only_orders() -> None:
    with _patch_loader(None), pytest.raises(AppError) as exc:
        resolve_operator_refund_destination(
            _Service(), order_id=ORDER_ID, requested_momo="0971234567"
        )
    assert exc.value.code == "refund.destination_unverified"
    assert exc.value.http_status == 422


def test_auth_outage_is_retryable_not_parked() -> None:
    with _patch_loader(AuthLookupError("down")), pytest.raises(AppError) as exc:
        resolve_operator_refund_destination(_Service(), order_id=ORDER_ID, requested_momo=None)
    assert exc.value.code == "refund.destination_check_unavailable"
    assert exc.value.http_status == 503


def test_unknown_order_is_404() -> None:
    service = _Service()
    service.client = _Client({})  # no customer_id
    with _patch_loader(PAID_BY), pytest.raises(AppError) as exc:
        resolve_operator_refund_destination(service, order_id=ORDER_ID, requested_momo=None)
    assert exc.value.http_status == 404


def test_mask_never_reveals_more_than_three_digits() -> None:
    assert dest_mod._mask("+260971234567") == "…567"


# --- Wiring: each operator path pays the verified number, not the request's ----------


def test_dispute_resolve_pays_verified_number_not_request_number() -> None:
    from app.services.disputes import service as disputes_service

    snapshot = MagicMock(order_id=ORDER_ID)
    with (
        patch.object(disputes_service, "load_dispute_snapshot", return_value=snapshot),
        patch.object(disputes_service, "resolve_transition", return_value=object()),
        patch.object(disputes_service, "ensure_refund_allowed"),
        patch.object(disputes_service, "_refuse_refund_after_release"),
        patch.object(disputes_service, "assert_refund_not_by_hand"),
        patch.object(
            disputes_service,
            "resolve_operator_refund_destination",
            side_effect=AppError("refund.destination_mismatch", "x", 422),
        ) as resolver,
        patch.object(disputes_service, "execute_refund") as execute,
    ):
        with pytest.raises(AppError) as exc:
            disputes_service.resolve(
                MagicMock(),
                dispute_id=str(uuid.uuid4()),
                admin_user_id=str(uuid.uuid4()),
                decision="resolved_refund",
                admin_decision="refund",
                customer_momo="0761111111",
                customer_rail="mtn",
            )
    assert exc.value.code == "refund.destination_mismatch"
    assert resolver.call_args.kwargs == {"order_id": ORDER_ID, "requested_momo": "0761111111"}
    execute.assert_not_called()


def test_dispute_resolve_passes_resolved_destination_to_execute_refund() -> None:
    from app.services.disputes import service as disputes_service

    snapshot = MagicMock(order_id=ORDER_ID)
    with (
        patch.object(disputes_service, "load_dispute_snapshot", return_value=snapshot),
        patch.object(disputes_service, "resolve_transition", return_value=object()),
        patch.object(disputes_service, "ensure_refund_allowed"),
        patch.object(disputes_service, "_refuse_refund_after_release"),
        patch.object(disputes_service, "assert_refund_not_by_hand"),
        patch.object(disputes_service, "resolve_operator_refund_destination", return_value=PAID_BY),
        patch.object(disputes_service, "execute_refund") as execute,
        patch.object(disputes_service, "transition_dispute", side_effect=RuntimeError("stop")),
    ):
        with pytest.raises(RuntimeError, match="stop"):
            disputes_service.resolve(
                MagicMock(),
                dispute_id=str(uuid.uuid4()),
                admin_user_id=str(uuid.uuid4()),
                decision="resolved_refund",
                admin_decision="refund",
                customer_momo=None,
                customer_rail="mtn",
            )
    kwargs = execute.call_args.kwargs
    assert (kwargs["customer_momo"], kwargs["customer_rail"]) == PAID_BY


def test_release_decision_needs_no_destination() -> None:
    from app.services.disputes import service as disputes_service

    snapshot = MagicMock(order_id=ORDER_ID)
    with (
        patch.object(disputes_service, "load_dispute_snapshot", return_value=snapshot),
        patch.object(disputes_service, "resolve_transition", return_value=object()),
        patch.object(disputes_service, "resolve_operator_refund_destination") as resolver,
        patch.object(
            disputes_service,
            "evaluate_and_release",
            return_value=ReleaseResult(order_id="o", outcome="released", reason="x"),
        ),
        patch.object(disputes_service, "transition_dispute", side_effect=RuntimeError("stop")),
    ):
        with pytest.raises(RuntimeError, match="stop"):
            disputes_service.resolve(
                MagicMock(),
                dispute_id=str(uuid.uuid4()),
                admin_user_id=str(uuid.uuid4()),
                decision="resolved_release",
                admin_decision="release",
            )
    resolver.assert_not_called()


@pytest.mark.asyncio
async def test_admin_refund_execute_pays_verified_number() -> None:
    from app.routers import refunds as refunds_router

    body = refunds_router.ExecuteRefundRequest(
        order_id=uuid.UUID(ORDER_ID), lane=1, customer_momo="0971234567", customer_rail="mtn"
    )
    with (
        patch.object(
            refunds_router, "resolve_operator_refund_destination", return_value=PAID_BY
        ) as resolver,
        patch.object(refunds_router, "execute_refund", side_effect=RuntimeError("stop")) as exe,
    ):
        with pytest.raises(RuntimeError, match="stop"):
            await refunds_router.admin_execute_refund(
                body, service_client=MagicMock(), recorder=MagicMock(actor_id="admin")
            )
    assert resolver.call_args.kwargs == {"order_id": ORDER_ID, "requested_momo": "0971234567"}
    assert (exe.call_args.kwargs["customer_momo"], exe.call_args.kwargs["customer_rail"]) == PAID_BY


def test_request_models_accept_missing_number() -> None:
    from app.routers.admin_disputes import DecideDisputeRequest
    from app.routers.disputes import ResolveRequest
    from app.routers.refunds import ExecuteRefundRequest

    assert ExecuteRefundRequest(order_id=uuid.uuid4(), lane=1).customer_momo is None
    assert DecideDisputeRequest(decision="release", note="ok").customer_momo is None
    assert ResolveRequest(decision="resolved_release", admin_decision="ok").customer_momo is None


# --- Real loader against fake table rows (no Postgres) -------------------------------


class _TableClient:
    def __init__(self, tables: dict[str, Any]) -> None:
        self._tables = tables

    def table(self, name: str) -> _Query:
        return _Query(self._tables.get(name))


class _TableService:
    def __init__(self, tables: dict[str, Any]) -> None:
        self.client = _TableClient(tables)


def _tables(*, payment: Any, profile_phone: str | None = None) -> dict[str, Any]:
    return {
        "orders": {"customer_id": CUSTOMER_ID, "checkout_group_id": str(uuid.uuid4())},
        "payments": payment,
        "profiles": {"phone": profile_phone} if profile_phone else None,
    }


def test_real_loader_sends_to_payer_phone_not_requested_number() -> None:
    svc = _TableService(_tables(payment={"rail": "airtel", "raw": {"payer_phone": "0971234567"}}))
    assert resolve_operator_refund_destination(svc, order_id=ORDER_ID, requested_momo=None) == (
        "+260971234567",
        "airtel",
    )
    with pytest.raises(AppError) as exc:
        resolve_operator_refund_destination(svc, order_id=ORDER_ID, requested_momo="0966000111")
    assert exc.value.code == "refund.destination_mismatch"
    assert exc.value.details == {"expected_number_ending": "…567"}


def test_real_loader_card_only_order_without_confirmed_phone_is_unverified() -> None:
    svc = _TableService(_tables(payment={"rail": "card", "raw": {}}, profile_phone="+260966000111"))
    with patch(
        "app.services.events.refund_jobs.lookup_confirmed_phone_strict",
        return_value=None,
    ):
        with pytest.raises(AppError) as exc:
            resolve_operator_refund_destination(svc, order_id=ORDER_ID, requested_momo="0966000111")
    assert exc.value.code == "refund.destination_unverified"
    assert exc.value.http_status == 422


def test_real_loader_card_order_uses_sms_confirmed_phone_matching_profile() -> None:
    svc = _TableService(_tables(payment={"rail": "card", "raw": {}}, profile_phone="0966000111"))
    with patch(
        "app.services.events.refund_jobs.lookup_confirmed_phone_strict",
        return_value="+260966000111",
    ):
        assert resolve_operator_refund_destination(svc, order_id=ORDER_ID, requested_momo=None) == (
            "+260966000111",
            "mtn",
        )
