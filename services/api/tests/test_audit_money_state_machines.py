"""Deep audit (BIG TASK 9/10): money + state-machine failure paths and static guards.

Tests only — no production money behaviour changes. Bugs found are documented via
xfail markers and listed in the audit PR body for security review.
"""

from __future__ import annotations

import ast
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from app.routers.checkout_payment import DEFAULT_COD_CAP_NGEWEE
from app.services.coupons import store as coupon_store
from app.services.coupons.rules import CouponError, check_window
from app.services.disputes.state import (
    ActorRole as DisputeActorRole,
)
from app.services.disputes.state import (
    DisputeEvent,
    DisputeStatus,
    DisputeTransitionError,
)
from app.services.disputes.state import (
    resolve_transition as resolve_dispute_transition,
)
from app.services.escrow import release as escrow_release
from app.services.kyc.state_machine import (
    KycApplicationStatus,
    KycTransitionError,
    _guard_transition,
)
from app.services.orders.state import (
    ActorRole,
    OrderEvent,
    OrderStatus,
)
from app.services.orders.state import (
    resolve_transition as resolve_order_transition,
)
from app.services.payments.door import DEFAULT_COD_CAP_NGWEE
from app.services.payments.money import major_str_to_ngwee, ngwee_to_major_str
from app.services.payments.state import (
    PaymentEvent,
    PaymentStatus,
    PaymentTransitionError,
    apply_payment_status,
    process_webhook_event,
    release_checkout_for_retry,
    should_apply_status,
    transition_payment,
)
from tests.support.webhook_evidence import verified_webhook_row
from tests.test_payment_state import (
    ACTOR_ID,
    CHECKOUT_GROUP_ID,
    FakeServiceClient,
    FakeSupabaseClient,
    FakeTable,
    _seed_payment,
)

APP_DIR = Path(__file__).resolve().parents[1] / "app"
REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS_DIR = REPO_ROOT / "supabase" / "migrations"

MONEY_PATH_FILES = [
    "routers/checkout_payment.py",
    "routers/checkout.py",
    "routers/checkout_group.py",
    "routers/cod.py",
    "routers/payment_status.py",
    "routers/payments_card.py",
    "routers/webhooks_lenco.py",
    "routers/internal_payment_sweeper.py",
    "routers/internal_payouts.py",
    "routers/vendor_payouts.py",
    "routers/admin_disputes.py",
    "routers/admin_kyc.py",
]
MONEY_PATH_DIRS = [
    "services/cart",
    "services/orders",
    "services/payments",
    "services/escrow",
    "services/ledger",
    "services/payouts",
    "services/refunds",
    "services/disputes",
    "services/kyc",
    "services/coupons",
]

# Modules allowed to patch ``status`` on guarded money tables via PostgREST (CAS or
# audited transitions). Everything else in money paths must use SQL/RPC guards.
STATUS_UPDATE_ALLOWLIST = {
    APP_DIR / "services/payments/state.py",
    APP_DIR / "services/refunds/state.py",
    APP_DIR / "services/payouts/retry.py",
    APP_DIR / "services/payouts/execution.py",
    APP_DIR / "services/disputes/state.py",
    APP_DIR / "services/kyc/state_machine.py",
    APP_DIR / "services/coupons/manage.py",
    APP_DIR / "services/returns/lane1.py",
}

MONEY_TABLES = ("orders", "payments", "refunds", "payouts", "disputes", "kyc_records")

_FLOAT_OFFENDER_RE = re.compile(
    r"\bfloat\s*\(|:\s*float\b|float\s*\[|as\s+float\b",
    re.IGNORECASE,
)
_MONEY_FLOAT_LINE_RE = re.compile(
    r"(ngwee|amount_major|major_str|unit_price|line_total|gross_|net_|commission_|"
    r"refund_|payout_|escrow|cod_cap|collectable|discount_ngwee|fee_ngwee|paid_ngwee)",
    re.IGNORECASE,
)
_NGWEE_HINT_RE = re.compile(
    r"ngwee|amount_major|major_str|zmw|escrow|ledger|payout|refund|cod",
    re.I,
)


def _money_python_files() -> list[Path]:
    paths = [APP_DIR / rel for rel in MONEY_PATH_FILES]
    for rel in MONEY_PATH_DIRS:
        paths.extend((APP_DIR / rel).rglob("*.py"))
    return sorted({p for p in paths if p.is_file()})


def test_audit_money_paths_grep_forbids_float_on_ngwee_surfaces() -> None:
    """Static guard: no float() / float annotations on money-path modules touching ngwee."""
    offenders: list[str] = []
    for path in _money_python_files():
        text = path.read_text(encoding="utf-8")
        if not _NGWEE_HINT_RE.search(text):
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.split("#", 1)[0]
            if _MONEY_FLOAT_LINE_RE.search(stripped) and _FLOAT_OFFENDER_RE.search(stripped):
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {stripped.strip()}")
    assert offenders == [], "float must not appear on money/ngwee paths:\n" + "\n".join(offenders)


def test_audit_money_helpers_module_has_no_float_computation() -> None:
    """Regression anchor for app/services/payments/money.py (Decimal-only)."""
    money_path = APP_DIR / "services/payments/money.py"
    tree = ast.parse(money_path.read_text(encoding="utf-8"), filename=str(money_path))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(getattr(node.func, "id", None), str):
            if node.func.id == "float":
                offenders.append(f"float() at line {node.lineno}")
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            offenders.append(f"float literal {node.value!r} at line {node.lineno}")
    assert offenders == []


def test_audit_major_str_rejects_float_input() -> None:
    with pytest.raises(TypeError, match="floats are forbidden"):
        major_str_to_ngwee(12.34)  # type: ignore[arg-type]


def test_audit_ngwee_roundtrip_never_returns_float() -> None:
    out = ngwee_to_major_str(123_456)
    assert isinstance(out, str)
    assert not isinstance(out, float)


def test_audit_migrations_orders_status_guard_trigger_present() -> None:
    sql = (MIGRATIONS_DIR / "0005_orders.sql").read_text(encoding="utf-8")
    assert "guard_orders_status_update" in sql
    assert "orders_guard_status_update" in sql


def test_audit_migrations_kyc_integrity_guard_present() -> None:
    sql = (MIGRATIONS_DIR / "0056_kyc_integrity.sql").read_text(encoding="utf-8")
    assert "guard_kyc_record_integrity" in sql
    assert "kyc_records_guard_integrity" in sql


def test_audit_app_routers_do_not_raw_patch_money_table_status() -> None:
    """Routers must not PostgREST-update status on guarded money entities."""
    offenders: list[str] = []
    for path in (APP_DIR / "routers").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for table in MONEY_TABLES:
            pattern = re.compile(
                rf'table\([\'"]{table}[\'"]\)[\s\S]{{0,400}}?\.update\([\'"]{{',
                re.MULTILINE,
            )
            for match in pattern.finditer(text):
                snippet = match.group(0)
                if "status" in snippet and path not in STATUS_UPDATE_ALLOWLIST:
                    rel = path.relative_to(REPO_ROOT)
                    offenders.append(f"{rel}: raw {table}.status update near: {snippet[:120]!r}")
    assert offenders == [], "\n".join(offenders)


def test_audit_services_money_status_updates_are_allowlisted() -> None:
    offenders: list[str] = []
    pat = re.compile(
        r'table\([\'"](?:orders|payments|refunds|payouts|disputes|kyc_records)[\'"]\)'
        r"[\s\S]{0,500}?\.update\(\{[^}]*[\'\"]status[\'\"]",
        re.MULTILINE,
    )
    for rel in MONEY_PATH_DIRS:
        for path in (APP_DIR / rel).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            allowed = {p.resolve() for p in STATUS_UPDATE_ALLOWLIST}
            if pat.search(text) and path.resolve() not in allowed:
                offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], f"unexpected status writers: {offenders}"


# --- Payment: webhook replay / idempotency / out-of-order --------------------


@pytest.fixture
def pay_fake() -> FakeServiceClient:
    fake = FakeSupabaseClient()
    fake.tables["checkout_groups"].rows.append(
        {
            "id": CHECKOUT_GROUP_ID,
            "total_ngwee": 10_000,
            "status": "pending",
        }
    )
    return FakeServiceClient(fake)


def test_audit_payment_success_webhook_replay_is_idempotent(pay_fake: FakeServiceClient) -> None:
    payment_id = str(uuid.uuid4())
    reference = f"ord-{payment_id}"
    _seed_payment(pay_fake.client, payment_id=payment_id, status="ussd_pushed", reference=reference)
    observation = {
        "reference": reference,
        "amount_ngwee": 10_000,
        "currency": "ZMW",
        "provider_reference": "prov-1",
        "source": "audit",
    }
    first = apply_payment_status(
        pay_fake,
        payment_id=payment_id,
        incoming_status=PaymentStatus.SUCCESS,
        actor_id=ACTOR_ID,
        note="first success",
        observation=observation,
    )
    second = apply_payment_status(
        pay_fake,
        payment_id=payment_id,
        incoming_status=PaymentStatus.SUCCESS,
        actor_id=ACTOR_ID,
        note="replay success",
        observation=observation,
    )
    assert first is not None
    assert second is None
    assert pay_fake.client.tables["payments"].rows[0]["status"] == "success"
    success_audits = [
        r
        for r in pay_fake.client.tables["audit_log"].rows
        if r.get("after", {}).get("status") == "success"
    ]
    assert len(success_audits) == 1


def test_audit_payment_out_of_order_failed_after_success_is_ignored(
    pay_fake: FakeServiceClient,
) -> None:
    payment_id = str(uuid.uuid4())
    _seed_payment(pay_fake.client, payment_id=payment_id, status="success")
    outcome = apply_payment_status(
        pay_fake,
        payment_id=payment_id,
        incoming_status=PaymentStatus.FAILED,
        actor_id=ACTOR_ID,
        note="late failed webhook",
        observation={
            "reference": f"ord-{payment_id}",
            "amount_ngwee": 10_000,
            "currency": "ZMW",
            "provider_outcome": "failed",
            "source": "audit",
        },
    )
    assert outcome is None
    assert pay_fake.client.tables["payments"].rows[0]["status"] == "success"


def test_audit_payment_double_transition_compare_and_swap_raises(
    pay_fake: FakeServiceClient,
) -> None:
    payment_id = str(uuid.uuid4())
    _seed_payment(pay_fake.client, payment_id=payment_id, status="ussd_pushed")

    class RacingClient(FakeServiceClient):
        def __init__(self, inner: FakeSupabaseClient) -> None:
            super().__init__(inner)
            self._flipped = False

        @property
        def client(self) -> FakeSupabaseClient:
            return self._fake

    racing = RacingClient(pay_fake.client)
    original_update = racing.client.tables["payments"].update

    def racing_update(payload: dict[str, Any]) -> Any:
        if not racing._flipped and payload.get("status") == PaymentStatus.SUCCESS.value:
            for row in racing.client.tables["payments"].rows:
                if row["id"] == payment_id:
                    row["status"] = "expired"
            racing._flipped = True
        return original_update(payload)

    racing.client.tables["payments"].update = racing_update  # type: ignore[method-assign]

    with pytest.raises(PaymentTransitionError, match="Concurrent transition"):
        transition_payment(
            racing,
            payment_id=payment_id,
            event=PaymentEvent.SUCCESS,
            actor_id=ACTOR_ID,
            note="race",
        )


def test_audit_process_webhook_event_twice_does_not_double_transition(
    pay_fake: FakeServiceClient,
) -> None:
    payment_id = str(uuid.uuid4())
    reference = f"ord-{payment_id}"
    _seed_payment(pay_fake.client, payment_id=payment_id, status="pay_offline", reference=reference)
    webhook_id = str(uuid.uuid4())
    pay_fake.client.tables["webhook_events"].rows.append(
        verified_webhook_row(
            {
                "id": webhook_id,
                "provider": "lenco",
                "event_id": "evt-audit-dup",
                "processed_at": None,
                "raw": {
                    "event": "collection.successful",
                    "data": {
                        "reference": reference,
                        "status": "successful",
                        "amount": "100.00",
                        "currency": "ZMW",
                    },
                },
            }
        )
    )
    first = process_webhook_event(pay_fake, webhook_event_id=webhook_id)
    row = pay_fake.client.tables["webhook_events"].rows[0]
    row["processed_at"] = None
    second = process_webhook_event(pay_fake, webhook_event_id=webhook_id)
    assert first is not None
    assert second is None


def test_audit_payment_status_precedence_matrix_failure_paths() -> None:
    assert (
        should_apply_status(current=PaymentStatus.SUCCESS, incoming=PaymentStatus.FAILED) is False
    )
    assert (
        should_apply_status(current=PaymentStatus.FAILED, incoming=PaymentStatus.SUCCESS) is True
    )
    assert (
        should_apply_status(current=PaymentStatus.EXPIRED, incoming=PaymentStatus.SUCCESS) is True
    )


# --- Orders / disputes / KYC: out-of-order & double-submit (pure resolver) ---


def test_audit_order_illegal_transition_rejected() -> None:
    result = resolve_order_transition(
        from_status=OrderStatus.COMPLETED,
        event=OrderEvent.SHIP,
        actor_role=ActorRole.VENDOR,
        fulfilment="delivery",
    )
    assert result.permitted is False


def test_audit_order_cancel_from_shipped_requires_refund_path_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.orders import state as order_state

    snap = order_state.OrderSnapshot(
        id="o",
        status=OrderStatus.PLACED,
        fulfilment="delivery",
        checkout_group_id="g",
        cod=False,
        paid=True,
        has_collected_money=True,
    )
    monkeypatch.setattr(order_state, "_fetch_order_snapshot", lambda _oid: snap)
    with pytest.raises(order_state.RefundPathRequiredError):
        order_state.check_order_transition(
            order_id="o",
            event=OrderEvent.CANCEL,
            actor_role=ActorRole.CUSTOMER,
        )


def test_audit_dispute_illegal_transition_rejected() -> None:
    to_status = resolve_dispute_transition(
        from_status=DisputeStatus.RESOLVED_REFUND,
        event=DisputeEvent.VENDOR_RESPOND,
        actor_role=DisputeActorRole.VENDOR,
    )
    assert to_status is None


def test_audit_kyc_cannot_start_review_from_approved() -> None:
    with pytest.raises(KycTransitionError):
        _guard_transition(
            KycApplicationStatus.APPROVED,
            frozenset({KycApplicationStatus.SUBMITTED, KycApplicationStatus.UNDER_REVIEW}),
            KycApplicationStatus.UNDER_REVIEW,
        )


# --- Escrow hold/release + commission ----------------------------------------


def test_audit_escrow_net_plus_commission_equals_gross() -> None:
    gross = 10_000
    commission = 1_500

    class _C:
        commission_ngwee = commission

    monkey = pytest.MonkeyPatch()
    monkey.setattr(escrow_release, "compute_order_commission", lambda _s: _C())
    try:
        net = escrow_release.compute_net_ngwee(gross_ngwee=gross, commission_snapshot={})
    finally:
        monkey.undo()
    assert net + commission == gross


def test_audit_escrow_commission_cannot_exceed_gross() -> None:
    class _C:
        commission_ngwee = 1_500

    monkey = pytest.MonkeyPatch()
    monkey.setattr(escrow_release, "compute_order_commission", lambda _s: _C())
    try:
        with pytest.raises(ValueError):
            escrow_release.compute_net_ngwee(gross_ngwee=1_000, commission_snapshot={})
    finally:
        monkey.undo()


# --- COD cap K500 (50_000 ngwee) ---------------------------------------------


def test_audit_cod_cap_is_k500_in_ngwee() -> None:
    assert DEFAULT_COD_CAP_NGEWEE == 50_000
    assert DEFAULT_COD_CAP_NGWEE == 50_000
    assert major_str_to_ngwee("500.00") == DEFAULT_COD_CAP_NGEWEE


# --- Coupon release on expiry / cancel (failure paths) -----------------------


def test_audit_coupon_expired_code_raises_coupon_expired() -> None:
    from datetime import timedelta

    ends = datetime.now(UTC) - timedelta(days=1)
    rule = coupon_store.rule_from_row(
        {
            "id": "c1",
            "code": "OLDCODE",
            "funder": "vendor",
            "vendor_id": "v",
            "amount_ngwee": 200,
            "percent_bps": None,
            "kind": "fixed",
            "status": "active",
            "starts_at": "2020-01-01T00:00:00Z",
            "ends_at": ends.isoformat(),
            "total_limit": None,
            "per_user_limit": 1,
            "min_spend_ngwee": 0,
            "scope": "all",
            "scope_listing_id": None,
            "source": "vendor",
        }
    )
    with pytest.raises(CouponError) as exc:
        check_window(rule, now=datetime.now(UTC), user_id="u")
    assert exc.value.code == "coupon.expired"


def test_audit_coupon_paused_status_blocks_check_window() -> None:
    rule = coupon_store.rule_from_row(
        {
            "id": "c2",
            "code": "OFF",
            "funder": "vendor",
            "vendor_id": "v",
            "amount_ngwee": 200,
            "percent_bps": None,
            "kind": "fixed",
            "status": "paused",
            "starts_at": "2020-01-01T00:00:00Z",
            "ends_at": None,
            "total_limit": 1,
            "per_user_limit": 1,
            "min_spend_ngwee": 0,
            "scope": "all",
            "scope_listing_id": None,
            "source": "vendor",
        }
    )
    with pytest.raises(CouponError) as exc:
        check_window(rule, now=datetime.now(UTC), user_id="u")
    assert exc.value.code == "coupon.inactive"


# --- Known defect: checkout release after failed payment (documented) --------


@pytest.mark.xfail(
    strict=True,
    reason=(
        "release_checkout_for_retry filters .eq('status','pending') while resetting to "
        "'pending' — expired checkouts never unlock for retry "
        "(app/services/payments/state.py:828-833)"
    ),
)
def test_audit_failed_payment_releases_expired_checkout_for_retry(
    pay_fake: FakeServiceClient,
) -> None:
  group_id = CHECKOUT_GROUP_ID
  pay_fake.client.tables["checkout_groups"].rows[0]["status"] = "expired"
  release_checkout_for_retry(
      pay_fake,
      checkout_group_id=group_id,
      actor_id=ACTOR_ID,
      note="payment failed — retry",
  )
  assert pay_fake.client.tables["checkout_groups"].rows[0]["status"] == "pending"


def test_audit_order_illegal_auto_release_by_vendor_is_rejected() -> None:
    result = resolve_order_transition(
        from_status=OrderStatus.PLACED,
        event=OrderEvent.AUTO_RELEASE,
        actor_role=ActorRole.VENDOR,
        fulfilment="delivery",
    )
    assert result.permitted is False


def test_audit_dispute_transition_error_on_illegal_admin_resolve_from_open() -> None:
    from app.services.disputes.state import transition_dispute

    dispute_id = str(uuid.uuid4())
    fake = FakeSupabaseClient()
    fake.tables["disputes"] = FakeTable()
    fake.tables["disputes"].rows.append(
        {
            "id": dispute_id,
            "order_id": str(uuid.uuid4()),
            "opener_user_id": str(uuid.uuid4()),
            "status": "open",
        }
    )
    service = FakeServiceClient(fake)
    with pytest.raises(DisputeTransitionError):
        transition_dispute(
            service,
            dispute_id=dispute_id,
            event=DisputeEvent.RESOLVE_REFUND,
            actor_role=DisputeActorRole.ADMIN,
            actor_id=str(uuid.uuid4()),
            note="illegal direct resolve",
        )