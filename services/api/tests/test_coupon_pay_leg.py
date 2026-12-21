"""Pure-function coverage for the staging-only coupon pay leg (no network, no database)."""

from __future__ import annotations

import importlib.util
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from app.services.coupons.manage import CouponCreateRequest, build_coupon_row
from app.services.coupons.store import normalize_code

DRILLS = Path(__file__).resolve().parents[3] / "scripts/drills"
STAGING = "iyasmrmbcrvlfxpzescb"
PROD = "dpadrlxukcjbewpqympu"


@pytest.fixture
def leg() -> Any:
    sys.path.insert(0, str(DRILLS))
    spec = importlib.util.spec_from_file_location(
        "coupon_pay_leg_under_test", DRILLS / "coupon_pay_leg.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    try:
        yield module
    finally:
        sys.modules.pop(spec.name, None)
        sys.path.remove(str(DRILLS))


def good_env() -> dict[str, str]:
    return {
        "SUPABASE_URL": f"https://{STAGING}.supabase.co",
        "SUPABASE_DB_URL": f"postgresql://postgres.{STAGING}:x@aws-0-eu.pooler.supabase.com:6543/postgres",
        "LENCO_SANDBOX_BASE_URL": "https://sandbox.example",
        "DRILL_API_BASE_URL": "https://api.staging.vergeo5.com",
        "LENCO_ENV": "sandbox",
        "SUPABASE_SERVICE_ROLE_KEY": "k",
        "SUPABASE_ANON_KEY": "a",
        "INTERNAL_RECONCILIATION_TOKEN": "t",
        "LENCO_API_TOKEN": "sandbox-token-for-tests",
    }


def test_staging_sandbox_env_passes_guards(leg: Any) -> None:
    assert leg.check_guards(good_env()) == []
    direct = good_env() | {
        "SUPABASE_DB_URL": f"postgresql://postgres:x@db.{STAGING}.supabase.co:5432/postgres"
    }
    assert leg.check_guards(direct) == []
    env = good_env() | {"DRILL_API_BASE_URL": "http://127.0.0.1:8001"}
    assert leg.check_guards(env) == []


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("SUPABASE_URL", f"https://{PROD}.supabase.co"),
        ("SUPABASE_URL", f"https://{STAGING}.supabase.co.evil.example"),
        ("SUPABASE_DB_URL", f"postgresql://postgres.{PROD}:x@pooler.example:5432/postgres"),
        ("DRILL_API_BASE_URL", "https://api.vergeo5.com"),
        ("DRILL_API_BASE_URL", "http://localhost:8000"),
        (
            "SUPABASE_DB_URL",
            f"postgresql://postgres.{PROD}:{STAGING}@aws-0-eu.pooler.supabase.com:6543/postgres",
        ),
        ("SUPABASE_DB_URL", f"postgresql://postgres:x@evil.example/{STAGING}"),
        ("PAYMENTS_ALLOW_PRODUCTION", "true"),
        ("LENCO_SANDBOX_BASE_URL", ""),
        ("LENCO_ENV", "production"),
        ("LENCO_ENV", ""),
        ("SUPABASE_SERVICE_ROLE_KEY", ""),
    ],
)
def test_anything_not_staging_or_not_sandbox_is_refused(leg: Any, key: str, bad: str) -> None:
    assert leg.check_guards(good_env() | {key: bad})


def test_coupon_body_is_a_valid_vendor_k2_single_use_coupon(leg: Any) -> None:
    now = datetime(2026, 12, 5, 21, 30, 45, tzinfo=UTC)
    body = leg.coupon_body("happy", now)
    assert re.fullmatch(r"[A-Z0-9][A-Z0-9-]{2,31}", body["code"])
    assert normalize_code(body["code"]) == body["code"]
    req = CouponCreateRequest(**body)
    row = build_coupon_row(
        req,
        funder="vendor",
        vendor_id="dc0c0de0-0000-4000-8000-000000000001",
        actor_id="a",
        max_percent_bps=5_000,
        today=date(2026, 12, 5),
    )
    assert row["funder"] == "vendor"
    assert row["kind"] == "fixed" and row["amount_ngwee"] == 200
    assert row["total_limit"] == 1 and row["per_user_limit"] == 1


def test_codes_differ_per_flow_and_time(leg: Any) -> None:
    t = datetime(2026, 12, 5, 21, 30, 45, tzinfo=UTC)
    assert leg.coupon_code("happy", t) != leg.coupon_code("cancel", t)
    assert leg.coupon_code("happy", t) != leg.coupon_code("happy", t.replace(second=46))


def test_order_groups_follow_the_fulfilment_result(leg: Any) -> None:
    resp = {
        "groups": [
            {
                "vendor_id": "v",
                "fulfilment": "pickup",
                "delivery_zone": None,
                "delivery_fee_ngwee": 0,
                "subtotal_ngwee": 2500,
                "pickup_location": {"id": "x"},
            }
        ]
    }
    assert leg.order_groups(resp) == [
        {
            "vendor_id": "v",
            "fulfilment": "pickup",
            "delivery_zone": None,
            "delivery_fee_ngwee": 0,
            "subtotal_ngwee": 2500,
        }
    ]


def test_seed_sql_is_staging_only_and_rejects_non_uuids(leg: Any) -> None:
    good = "11111111-1111-4111-8111-111111111111"
    sql = leg.seed_sql(buyer_id=good, vendor_owner_id="22222222-2222-4222-8222-222222222222")
    assert PROD not in sql and "DROP" not in sql.upper() and "DELETE" not in sql.upper()
    assert "DRILL" in sql
    with pytest.raises(ValueError):
        leg.seed_sql(buyer_id="x'; drop table users;--", vendor_owner_id=good)


def test_blocked_run_never_touches_the_network(leg: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    import argparse

    for key in list(good_env()):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LENCO_ENV", "production")
    out = leg.run(argparse.Namespace(scenario="all", report="/tmp/x.json"))
    assert out["verdict"] == "BLOCKED_EXTERNAL" and out["blockers"]


def test_signed_webhook_passes_the_real_verifier_and_carries_the_k23_amount(leg: Any) -> None:
    from app.services.payments.webhook_verify import verify_lenco_webhook

    body, signature = leg.signed_collection_webhook(
        reference="ord-x.pay-y", amount_ngwee=2300, token="tok"
    )
    result = verify_lenco_webhook(raw_body=body, signature=signature, api_token="tok")
    assert result.valid
    assert result.raw is not None
    assert result.raw["event"] == "collection.successful"
    assert result.raw["data"]["amount"] == "23.00"
    assert result.raw["data"]["reference"] == "ord-x.pay-y"
    assert not result.flags
    bad = verify_lenco_webhook(raw_body=body, signature=signature, api_token="other")
    assert not bad.valid
