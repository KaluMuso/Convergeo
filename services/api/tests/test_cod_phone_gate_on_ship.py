"""A cash order cannot be marked sent until its phone confirmation is recorded.

Covers the paths that skipped the dispatch-board check: the shop's own "Mark
shipped" and the admin override.
"""

from __future__ import annotations

from typing import Any

import pytest
from app.errors import AppError
from app.services.orders import state
from app.services.orders.audit import SqlResult
from app.services.orders.state import ActorRole, OrderEvent, transition_order
from tests import test_courier_dispatch as _dispatch_tests
from tests.rls.conftest import PgConn
from tests.test_courier_dispatch import ADMIN_ID, _make_order, _order_status, _sql_ok

db = _dispatch_tests.db
db_url_env = _dispatch_tests.db_url_env

ACTOR = "11111111-1111-1111-1111-111111111111"
ORDER = "22222222-2222-2222-2222-222222222222"
GROUP = "33333333-3333-3333-3333-333333333333"


def _fake_sql(monkeypatch: pytest.MonkeyPatch, *, refuse: str | None) -> list[str]:
    scripts: list[str] = []

    def run(script: str) -> SqlResult:
        scripts.append(script)
        if "BEGIN;" in script:
            return SqlResult(ok=False, rows=[], error=refuse or "stop here")
        if "cod_phone_confirmed_at IS NOT NULL" in script:
            return SqlResult(ok=True, rows=["false"])
        return SqlResult(ok=True, rows=[f"{ORDER}|processing|delivery|{GROUP}|true|false|false"])

    monkeypatch.setattr(state, "run_sql_script", run)
    return scripts


@pytest.mark.parametrize(
    ("actor_role", "message_key"),
    [
        (ActorRole.VENDOR, "vendor.orders.errors.cashPhoneUnconfirmed"),
        (ActorRole.ADMIN, "admin.orders.codPhoneConfirm.required"),
    ],
)
def test_refusal_carries_code_and_plain_message_key(
    monkeypatch: pytest.MonkeyPatch, actor_role: ActorRole, message_key: str
) -> None:
    scripts = _fake_sql(monkeypatch, refuse="ERROR: ORDER_COD_PHONE_UNCONFIRMED")
    with pytest.raises(AppError) as exc:
        transition_order(
            order_id=ORDER,
            event=OrderEvent.SHIP,
            actor_role=actor_role,
            actor_id=ACTOR,
            note="sent",
        )
    assert exc.value.code == "cod_phone_confirm_required"
    assert exc.value.http_status == 409
    assert exc.value.details is not None
    assert exc.value.details["message_key"] == message_key
    assert "o.cod AND o.cod_phone_confirmed_at IS NULL" in scripts[-1]


def test_other_steps_do_not_ask_for_the_phone(monkeypatch: pytest.MonkeyPatch) -> None:
    scripts = _fake_sql(monkeypatch, refuse=None)
    with pytest.raises(RuntimeError):
        transition_order(
            order_id=ORDER,
            event=OrderEvent.READY_FOR_COLLECTION,
            actor_role=ActorRole.VENDOR,
            actor_id=ACTOR,
            note="ready",
        )
    assert "cod_phone_confirmed_at" not in scripts[-1]


def test_courier_preflight_refuses_before_anything_is_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts = _fake_sql(monkeypatch, refuse=None)
    with pytest.raises(AppError) as exc:
        state.check_order_transition(
            order_id=ORDER, event=OrderEvent.SHIP, actor_role=ActorRole.ADMIN
        )
    assert exc.value.code == "cod_phone_confirm_required"
    assert not any("BEGIN;" in script for script in scripts)


def _ship(order_id: str, **overrides: Any) -> None:
    transition_order(
        order_id=order_id,
        event=OrderEvent.SHIP,
        actor_role=ActorRole.ADMIN,
        actor_id=ADMIN_ID,
        note="sent",
        **overrides,
    )


@pytest.mark.usefixtures("db_url_env")
class TestOnRealPostgres:
    @pytest.mark.parametrize("status", ["processing", "ready"])
    def test_unconfirmed_cash_order_stays_unsent(self, db: PgConn, status: str) -> None:
        order_id = _make_order(db, status=status, phone_confirmed=False)
        with pytest.raises(AppError) as exc:
            _ship(order_id)
        assert exc.value.code == "cod_phone_confirm_required"
        assert _order_status(db, order_id) == status

        _sql_ok(
            db,
            f"UPDATE public.orders SET cod_phone_confirmed_at = now() WHERE id = '{order_id}';",
        )
        _ship(order_id)
        assert _order_status(db, order_id) == "shipped"

    def test_online_paid_order_is_unaffected(self, db: PgConn) -> None:
        order_id = _make_order(db, cod=False)
        _sql_ok(
            db,
            "INSERT INTO public.payments (checkout_group_id, provider, rail, amount_ngwee, "
            "status, lenco_reference) SELECT checkout_group_id, 'lenco', 'mtn', 1000, "
            f"'success', 'pay-gate-{order_id}' FROM public.orders WHERE id = '{order_id}';",
        )
        _ship(order_id)
        assert _order_status(db, order_id) == "shipped"
