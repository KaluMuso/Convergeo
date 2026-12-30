"""Never-silent events are emitted once, after commit, and never break the transition."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.services.notifications import lifecycle
from tests.test_event_wiring import (
    CHECKOUT_GROUP_ID,
    CUSTOMER_ID,
    ORDER_ID,
    VENDOR_ID,
    VENDOR_OWNER_ID,
    _FakeClient,
    _FakeTable,
    _outbox,
)

PAYMENT_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
PAYOUT_ID = "99999999-9999-9999-9999-999999999999"
DISPUTE_ID = "88888888-8888-8888-8888-888888888888"


def _client() -> _FakeClient:
    client = _FakeClient()
    client.tables["orders"] = _FakeTable()
    client.tables["payments"] = _FakeTable()
    client.tables["payouts"] = _FakeTable()
    client.tables["vendors"].rows.append(
        {
            "id": VENDOR_ID,
            "owner_user_id": VENDOR_OWNER_ID,
            "payout_msisdn": "+260971231234",
            "payout_rail": "mtn",
            "display_name": "Vergeo Gadgets",
        }
    )
    client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "customer_id": CUSTOMER_ID}
    )
    client.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "vendor_id": VENDOR_ID,
            "customer_id": CUSTOMER_ID,
            "delivery_fee_ngwee": 2000,
        }
    )
    client.tables["order_items"] = _FakeTable()
    client.tables["order_items"].rows.extend(
        [
            {"order_id": ORDER_ID, "qty": 2, "unit_price_ngwee": 5000},
            {"order_id": ORDER_ID, "qty": 1, "unit_price_ngwee": 1500},
        ]
    )
    client.tables["payments"].rows.append(
        {"id": PAYMENT_ID, "checkout_group_id": CHECKOUT_GROUP_ID, "amount_ngwee": 12345}
    )
    client.tables["payouts"].rows.append(
        {"id": PAYOUT_ID, "vendor_id": VENDOR_ID, "amount_ngwee": 290000, "resolve_snapshot": {}}
    )
    return client


def _templates(client: _FakeClient) -> list[str]:
    return [row["template"] for row in _outbox(client)]


CASES: list[tuple[str, Any, str, str]] = [
    (
        "order_confirmed",
        lambda c: lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=c),
        "order_confirmed",
        CUSTOMER_ID,
    ),
    (
        "order_cancelled",
        lambda c: lifecycle.notify_order_transition(ORDER_ID, "cancelled", client=c),
        "order_cancelled",
        CUSTOMER_ID,
    ),
    (
        "order_completed",
        lambda c: lifecycle.notify_order_transition(ORDER_ID, "completed", client=c),
        "order_completed",
        CUSTOMER_ID,
    ),
    (
        "payment_failed",
        lambda c: lifecycle.notify_payment_failed(PAYMENT_ID, client=c),
        "payment_failed",
        CUSTOMER_ID,
    ),
    (
        "payout_sent",
        lambda c: lifecycle.notify_vendor_payout(PAYOUT_ID, sent=True, client=c),
        "payout_sent",
        VENDOR_OWNER_ID,
    ),
    (
        "payout_failed",
        lambda c: lifecycle.notify_vendor_payout(PAYOUT_ID, sent=False, client=c),
        "payout_failed",
        VENDOR_OWNER_ID,
    ),
    (
        "dispute_opened",
        lambda c: lifecycle.notify_dispute_opened(DISPUTE_ID, ORDER_ID, client=c),
        "dispute_opened",
        VENDOR_OWNER_ID,
    ),
    (
        "dispute_resolved",
        lambda c: lifecycle.notify_dispute_resolved(
            DISPUTE_ID, ORDER_ID, "resolved_refund", client=c
        ),
        "dispute_resolved",
        CUSTOMER_ID,
    ),
    (
        "ticket_issued",
        lambda c: lifecycle.notify_tickets_issued(ORDER_ID, "Jazz Night", client=c),
        "ticket_issued",
        CUSTOMER_ID,
    ),
]


@pytest.mark.parametrize(
    ("name", "fire", "template", "recipient"), CASES, ids=[c[0] for c in CASES]
)
def test_event_is_enqueued_exactly_once_even_when_retried(
    name: str, fire: Any, template: str, recipient: str
) -> None:
    client = _client()
    fire(client)
    fire(client)  # retry of the same committed transition
    assert _templates(client) == [template]
    assert _outbox(client)[0]["payload"]["recipient_id"] == recipient


def test_payout_payload_is_integer_ngwee_with_destination() -> None:
    client = _client()
    lifecycle.notify_vendor_payout(PAYOUT_ID, sent=True, client=client)
    payload = _outbox(client)[0]["payload"]
    assert payload["amount_ngwee"] == 290000
    assert payload["destination_label"] == "MTN number ending 1234"


def test_customer_refund_payouts_never_notify_the_vendor() -> None:
    client = _client()
    client.tables["payouts"].rows[0]["resolve_snapshot"] = {"kind": "customer_refund"}
    lifecycle.notify_vendor_payout(PAYOUT_ID, sent=True, client=client)
    assert _outbox(client) == []


def test_helpers_swallow_a_broken_client() -> None:
    class Broken:
        def table(self, _name: str) -> Any:
            raise RuntimeError("db down")

    broken = Broken()
    lifecycle.notify_order_transition(ORDER_ID, "cancelled", client=broken)
    lifecycle.notify_payment_failed(PAYMENT_ID, client=broken)
    lifecycle.notify_vendor_payout(PAYOUT_ID, sent=True, client=broken)
    lifecycle.notify_dispute_opened(DISPUTE_ID, ORDER_ID, client=broken)
    lifecycle.notify_tickets_issued(ORDER_ID, "x", client=broken)


# --- hooks: notified after commit, and a notification failure never affects the transition


def _order_transition(monkeypatch: pytest.MonkeyPatch, notify: Any) -> Any:
    from app.services.notifications import lifecycle as lc
    from app.services.orders import state

    snapshot = state.OrderSnapshot(
        id=ORDER_ID,
        status=state.OrderStatus.PLACED,
        fulfilment="delivery",
        checkout_group_id=CHECKOUT_GROUP_ID,
        cod=True,
        paid=False,
    )
    monkeypatch.setattr(state, "_fetch_order_snapshot", lambda *_a, **_k: snapshot)
    monkeypatch.setattr(
        state, "_validate_snapshot_transition", lambda *_a, **_k: state.OrderStatus.CANCELLED
    )
    monkeypatch.setattr(
        state,
        "run_sql_script",
        lambda *_a, **_k: SimpleNamespace(ok=True, rows=["cancelled"], error=None),
    )
    monkeypatch.setattr(lc, "notify_order_transition", notify)
    return state.transition_order(
        order_id=ORDER_ID,
        event=state.OrderEvent.CANCEL,
        actor_role=state.ActorRole.ADMIN,
        actor_id=VENDOR_OWNER_ID,
        note="cancel",
    )


def test_order_transition_notifies_after_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []
    outcome = _order_transition(monkeypatch, lambda oid, st, **_k: calls.append((oid, st)))
    assert outcome.to_status.value == "cancelled"
    assert calls == [(ORDER_ID, "cancelled")]


def test_order_transition_survives_notification_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("outbox down")

    outcome = _order_transition(monkeypatch, boom)
    assert outcome.to_status.value == "cancelled"


@pytest.mark.parametrize("fails", [False, True])
def test_payment_failed_hook_never_changes_the_outcome(
    monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    from app.services.notifications import lifecycle as lc
    from app.services.payments import state

    sentinel = object()
    seen: list[str] = []

    def notify(payment_id: str, **_k: Any) -> None:
        seen.append(payment_id)
        if fails:
            raise RuntimeError("outbox down")

    monkeypatch.setattr(
        state,
        "_load_payment",
        lambda *_a, **_k: SimpleNamespace(
            status=state.PaymentStatus.USSD_PUSHED, raw={}, amount_ngwee=10000, rail="momo"
        ),
    )
    monkeypatch.setattr(state, "transition_payment", lambda *_a, **_k: sentinel)
    monkeypatch.setattr(lc, "notify_payment_failed", notify)
    client = SimpleNamespace(client=object())
    result = state.apply_payment_status(
        client,
        payment_id=PAYMENT_ID,
        incoming_status=state.PaymentStatus.FAILED,
        actor_id=VENDOR_OWNER_ID,
        note="failed",
    )
    assert result is sentinel
    assert seen == [PAYMENT_ID]


def test_order_row_selects_only_columns_that_exist_on_orders() -> None:
    """Prod orders has no total_ngwee; selecting it failed every order_cancelled send (#1296)."""
    from unittest.mock import MagicMock

    from app.services.notifications.lifecycle import _order_row

    client = MagicMock()
    chain = client.table.return_value.select.return_value.eq.return_value.maybe_single
    chain.return_value.execute.return_value.data = {"id": ORDER_ID}

    _order_row(client, ORDER_ID)

    client.table.assert_called_once_with("orders")
    selected = client.table.return_value.select.call_args.args[0]
    assert "total_ngwee" not in selected
    assert {"id", "vendor_id", "customer_id"} <= {part.strip() for part in selected.split(",")}


def test_vendor_accept_tells_the_customer_with_total_and_shop_name() -> None:
    """COD pilot blocker: accept used to queue only the unmapped order_status_changed row."""
    client = _client()
    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)

    (row,) = _outbox(client)
    assert row["template"] == "order_confirmed"
    payload = row["payload"]
    assert payload["total_ngwee"] == 2 * 5000 + 1500 + 2000
    assert isinstance(payload["total_ngwee"], int)
    assert payload["vendor_name"] == "Vergeo Gadgets"
    assert payload["order_reference"] == ORDER_ID[:8].upper()
    assert payload["recipient_id"] == CUSTOMER_ID
    assert payload["track_url"].endswith(f"/account/orders/{ORDER_ID}")


def test_accept_payload_renders_the_whatsapp_message(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.notifications.templates.whatsapp import render_whatsapp_template

    client = _client()
    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)
    payload = {**_outbox(client)[0]["payload"], "to": "+260971000001", "locale": "en"}

    monkeypatch.delenv("WHATSAPP_ORDER_TEMPLATES_V2", raising=False)
    assert render_whatsapp_template("order_confirmed", payload).meta_template_name == (
        "order_confirmed"
    )
    monkeypatch.setenv("WHATSAPP_ORDER_TEMPLATES_V2", "true")
    v2 = render_whatsapp_template("order_confirmed", payload)
    assert v2.meta_template_name == "order_accepted"
    assert v2.body_parameters[1] == "Vergeo Gadgets"


def test_accept_without_readable_lines_sends_the_plain_email_and_never_raises() -> None:
    client = _client()
    client.tables["order_items"].rows.clear()

    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)

    # No guessed total: only the plain "confirmed" status email, which carries no amount.
    (row,) = _outbox(client)
    assert row["channel"] == "email"
    assert row["template"] == "order_status_changed"
    assert "total_ngwee" not in row["payload"]


def test_accept_with_a_broken_order_lookup_sends_nothing_and_never_raises() -> None:
    class _Boom:
        def table(self, _name: str) -> Any:
            raise RuntimeError("db down")

    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=_Boom())


def test_accept_without_a_shop_name_still_notifies_without_inventing_one() -> None:
    client = _client()
    client.tables["vendors"].rows[0].pop("display_name")

    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)

    (row,) = _outbox(client)
    assert "vendor_name" not in row["payload"]


def test_other_vendor_statuses_do_not_emit_order_confirmed() -> None:
    client = _client()
    for status in ("processing", "shipped", "ready"):
        lifecycle.notify_order_transition(ORDER_ID, status, client=client)
        assert _outbox(client) == []
    assert "order_confirmed" not in _templates(client)

    lifecycle.notify_order_transition(ORDER_ID, "delivered", client=client)
    rows = _outbox(client)
    assert "order_confirmed" not in _templates(client)
    whatsapp = [row for row in rows if row.get("channel") == "whatsapp"]
    assert len(whatsapp) == 1
    assert whatsapp[0]["template"] == "order_delivered"


def test_committed_confirm_transition_reaches_the_notifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.orders import state

    seen: list[tuple[str, str]] = []
    monkeypatch.setattr(
        lifecycle, "notify_order_transition", lambda oid, st, **_k: seen.append((oid, st))
    )
    state._notify_committed_transition(ORDER_ID, "confirmed")
    assert seen == [(ORDER_ID, "confirmed")]


def test_accept_total_is_net_of_the_coupon_like_the_order_page() -> None:
    client = _client()
    client.tables["orders"].rows[0]["coupon_discount_ngwee"] = 1500

    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)

    (row,) = _outbox(client)
    assert row["payload"]["total_ngwee"] == 2 * 5000 + 1500 + 2000 - 1500


def test_accept_total_never_goes_negative_on_an_oversized_coupon() -> None:
    client = _client()
    client.tables["orders"].rows[0]["coupon_discount_ngwee"] = 999_999

    lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)

    (row,) = _outbox(client)
    assert row["payload"]["total_ngwee"] == 0


def test_accept_total_matches_the_customer_order_summary() -> None:
    """One formula for the message and the order page, with and without a coupon."""
    from app.routers.customer_orders import (
        OrderItemSummary,
        _build_order_summary,
        _order_discount_ngwee,
    )

    for discount in (0, 1500):
        client = _client()
        order_row = client.tables["orders"].rows[0]
        order_row["coupon_discount_ngwee"] = discount
        lifecycle.notify_order_transition(ORDER_ID, "confirmed", client=client)
        (row,) = _outbox(client)
        items = [
            OrderItemSummary(id="a", title="A", qty=2, unit_price_ngwee=5000),
            OrderItemSummary(id="b", title="B", qty=1, unit_price_ngwee=1500),
        ]
        summary = _build_order_summary(
            order_row={
                **order_row,
                "status": "confirmed",
                "fulfilment": "delivery",
                "cod": True,
                "created_at": "2026-12-20T00:00:00Z",
            },
            vendor_name="Vergeo Gadgets",
            items=items,
            paid=False,
        )
        assert _order_discount_ngwee(order_row) == discount
        assert row["payload"]["total_ngwee"] == summary.total_ngwee
