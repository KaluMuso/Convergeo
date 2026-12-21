#!/usr/bin/env python3
"""STAGING-ONLY pay leg for the K2 vendor-coupon money journey.

`money_journey.py` only picks an EXISTING paid pickup order. This script makes those
orders, then hands each one to the journey:

  1. Ensures two tagged synthetic users (DRILL buyer + DRILL vendor owner) exist, via the
     Supabase Auth Admin API (service role), and reuses them on every run. A fresh random
     password is set in memory each run and used to sign in; nothing is stored or printed.
  2. Ensures a DRILL vendor (active, approved KYC, ledger accounts, pickup location) and a
     K25 returnable pickup listing exist (idempotent SQL, fixed ids).
  3. For each scenario: the vendor creates a fixed-K2, single-use coupon through the real
     API, the buyer carts the listing, runs checkout (contact, fulfilment, coupon, payment)
     and pays with the sandbox Mobile Money success number, then waits for the payment.
  4. Runs `money_journey.py --scenario coupon_<flow>` against that order.

Hard guards (it refuses to start otherwise): the Supabase URL and DB URL must be the staging
project (never the production project ref), the API base must be the staging API or the
host-local staging port, LENCO_ENV must be `sandbox`. The `coupons` flag must already be ON
in staging (the merge thread flips it around the run); this script never touches flags.

Usage (on the staging host, env from /root/vergeo5-api-staging.env):
  uv run python scripts/drills/coupon_pay_leg.py --scenario all --report /tmp/coupon.json
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

DRILLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DRILLS_DIR))

STAGING_REF = "iyasmrmbcrvlfxpzescb"
PROD_REF = "dpadrlxukcjbewpqympu"
ALLOWED_API_BASES = frozenset({"https://api.staging.vergeo5.com", "http://127.0.0.1:8001"})
COUPON_FLOWS = ("happy", "cancel", "return")
K2_NGWEE = 200
PRICE_NGWEE = 2_500  # K25 listing
MOMO_SUCCESS_NUMBER = "+260961111111"  # sandbox MTN success; checkout needs +260

TAG = "DRILL"
BUYER_EMAIL = "drill+coupon-buyer@example.com"
VENDOR_EMAIL = "drill+coupon-vendor@example.com"
BUYER_PHONE = "+260970009901"
VENDOR_PHONE = "+260970009902"
VENDOR_ID = "dc0c0de0-0000-4000-8000-000000000001"
LOCATION_ID = "dc0c0de0-0000-4000-8000-000000000002"
LISTING_ID = "dc0c0de0-0000-4000-8000-000000000003"
KYC_ID = "dc0c0de0-0000-4000-8000-000000000004"
IMAGE_ID = "dc0c0de0-0000-4000-8000-000000000005"
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class GuardError(RuntimeError):
    """The environment is not clearly staging + sandbox."""


def db_targets_staging(dsn: str) -> bool:
    """True only when the DSN's host or pooler user names exactly the staging project."""
    try:
        parsed = urlparse(dsn)
        host = (parsed.hostname or "").lower()
        user = unquote(parsed.username or "")
    except ValueError:
        return False
    if host == f"db.{STAGING_REF}.supabase.co" and user == "postgres":
        return True
    return host.endswith(".pooler.supabase.com") and user == f"postgres.{STAGING_REF}"


def check_guards(env: dict[str, str]) -> list[str]:
    """Pure: every reason this run must NOT start (empty list = staging + sandbox)."""
    errors: list[str] = []
    url = env.get("SUPABASE_URL", "").strip()
    host = urlparse(url).hostname or ""
    if host != f"{STAGING_REF}.supabase.co":
        errors.append("SUPABASE_URL is not the staging project")
    if PROD_REF in url or PROD_REF in env.get("SUPABASE_DB_URL", ""):
        errors.append("a production project ref is present")
    if not db_targets_staging(env.get("SUPABASE_DB_URL", "")):
        errors.append("SUPABASE_DB_URL is not exactly the staging project")
    api = env.get("DRILL_API_BASE_URL", "").strip().rstrip("/")
    if api not in ALLOWED_API_BASES:
        errors.append("DRILL_API_BASE_URL must be the staging API or http://127.0.0.1:8001")
    if env.get("LENCO_ENV", "").strip().lower() != "sandbox":
        errors.append("LENCO_ENV must be 'sandbox'")
    if env.get("PAYMENTS_ALLOW_PRODUCTION", "").strip().lower() in {"1", "true", "yes", "on"}:
        errors.append("PAYMENTS_ALLOW_PRODUCTION is set; refusing")
    if not env.get("LENCO_SANDBOX_BASE_URL", "").strip():
        errors.append("LENCO_SANDBOX_BASE_URL missing (the API must be on the Lenco sandbox)")
    for name in (
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_ANON_KEY",
        "INTERNAL_RECONCILIATION_TOKEN",
        "LENCO_API_TOKEN",
    ):
        if not env.get(name, "").strip():
            errors.append(f"{name} missing")
    return errors


def coupon_code(flow: str, now: datetime) -> str:
    """Unique, valid coupon code (A-Z0-9-, 3-32 chars)."""
    return f"DRILLK2-{flow.upper()}-{now.strftime('%d%H%M%S')}"


def coupon_body(flow: str, now: datetime) -> dict[str, Any]:
    day = now.astimezone(UTC).date()
    return {
        "code": coupon_code(flow, now),
        "title": f"{TAG} K2 {flow}",
        "kind": "fixed",
        "amount_ngwee": K2_NGWEE,
        "scope": "all",
        "min_spend_ngwee": 0,
        "starts_on": (day - timedelta(days=1)).isoformat(),
        "ends_on": (day + timedelta(days=2)).isoformat(),
        "total_limit": 1,
        "per_user_limit": 1,
    }


def order_groups(fulfilment_response: dict[str, Any]) -> list[dict[str, Any]]:
    """Build POST /orders `groups` from the fulfilment step result."""
    return [
        {
            "vendor_id": g["vendor_id"],
            "fulfilment": g["fulfilment"],
            "delivery_zone": g.get("delivery_zone"),
            "delivery_fee_ngwee": int(g["delivery_fee_ngwee"]),
            "subtotal_ngwee": int(g["subtotal_ngwee"]),
        }
        for g in fulfilment_response["groups"]
    ]


def seed_sql(*, buyer_id: str, vendor_owner_id: str) -> str:
    """Idempotent DRILL fixture SQL. Only fixed ids and validated uuids are interpolated."""
    for value in (buyer_id, vendor_owner_id):
        if not _UUID_RE.match(value):
            raise ValueError("not a uuid")
    return f"""
BEGIN;
SET LOCAL role service_role;
SET LOCAL "request.jwt.claims" = '{{"role":"service_role"}}';
INSERT INTO public.profiles (id, phone, display_name) VALUES
  ('{buyer_id}', '{BUYER_PHONE}', '{TAG} coupon buyer'),
  ('{vendor_owner_id}', '{VENDOR_PHONE}', '{TAG} coupon vendor')
ON CONFLICT (id) DO UPDATE SET phone = EXCLUDED.phone, display_name = EXCLUDED.display_name;
INSERT INTO public.user_roles (user_id, role) VALUES
  ('{buyer_id}', 'customer'), ('{vendor_owner_id}', 'vendor')
ON CONFLICT (user_id, role) DO NOTHING;
INSERT INTO public.vendors (id, owner_user_id, slug, display_name, status, kyc_tier)
VALUES ('{VENDOR_ID}', '{vendor_owner_id}', 'drill-coupon-vendor', '{TAG} coupon vendor',
        'active', 1)
ON CONFLICT (id) DO UPDATE SET status = 'active', kyc_tier = 1,
  owner_user_id = EXCLUDED.owner_user_id;
INSERT INTO public.ledger_accounts (kind, vendor_id)
SELECT k.kind, '{VENDOR_ID}'::uuid FROM (VALUES ('vendor_payable'), ('cod_receivable')) AS k(kind)
ON CONFLICT (kind, vendor_id) WHERE vendor_id IS NOT NULL DO NOTHING;
INSERT INTO public.kyc_records (id, vendor_id, tier, doc_storage_paths, momo_name_match, status,
                                reviewed_by, reviewed_at, decision_reason)
SELECT '{KYC_ID}', '{VENDOR_ID}', 1, ARRAY[]::text[], '{{"matched": true}}'::jsonb, 'approved',
       reviewed_by, timezone('utc', now()), '{TAG} staging fixture'
FROM public.kyc_records WHERE status = 'approved' AND reviewed_by IS NOT NULL LIMIT 1
ON CONFLICT (id) DO NOTHING;
INSERT INTO public.vendor_locations (id, vendor_id, lat, lng, landmark, label, area, city,
                                     province, phone_e164, is_primary, status)
SELECT '{LOCATION_ID}', '{VENDOR_ID}', lat, lng, landmark, '{TAG} pickup', area, city,
       province, '{VENDOR_PHONE}', true, 'active'
FROM public.vendor_locations WHERE status = 'active' ORDER BY created_at LIMIT 1
ON CONFLICT (id) DO UPDATE SET status = 'active', is_primary = true;
INSERT INTO public.vendor_listings (id, vendor_id, product_id, price_ngwee, condition,
  stock_mode, stock_qty, wholesale, moq, returnable, status, sku)
SELECT '{LISTING_ID}', '{VENDOR_ID}', p.id, {PRICE_NGWEE}, 'new', 'tracked', 500, false, 1,
       true, 'active', '{TAG}-COUPON-K25'
FROM public.products p WHERE p.status = 'active' ORDER BY p.created_at LIMIT 1
ON CONFLICT (id) DO UPDATE SET price_ngwee = {PRICE_NGWEE}, stock_qty = 500,
  status = 'active', returnable = true, wholesale = false, moq = 1;
INSERT INTO public.listing_images (id, listing_id, cloudinary_public_id, position)
SELECT '{IMAGE_ID}', '{LISTING_ID}', cloudinary_public_id, 1
FROM public.listing_images ORDER BY created_at LIMIT 1
ON CONFLICT (listing_id, position) DO NOTHING;
COMMIT;
BEGIN;
INSERT INTO public.listing_location_stock (listing_id, location_id, stock_qty)
VALUES ('{LISTING_ID}', '{LOCATION_ID}', 500)
ON CONFLICT (listing_id, location_id) DO UPDATE SET stock_qty = 500;
COMMIT;
"""


@dataclass
class Session:
    api: Any  # httpx.Client against the API
    supabase_url: str
    service_key: str
    anon_key: str

    def admin(self, method: str, path: str, **kw: Any) -> Any:
        import httpx

        resp = httpx.request(
            method,
            f"{self.supabase_url.rstrip('/')}/auth/v1/admin{path}",
            headers={
                "apikey": self.service_key,
                "Authorization": f"Bearer {self.service_key}",
            },
            timeout=30.0,
            **kw,
        )
        return resp

    def find_user(self, email: str) -> dict[str, Any] | None:
        for page in range(1, 21):
            resp = self.admin("GET", "/users", params={"page": page, "per_page": 200})
            resp.raise_for_status()
            users = resp.json().get("users", [])
            for user in users:
                if str(user.get("email", "")).lower() == email.lower():
                    return dict(user)
            if len(users) < 200:
                return None
        return None

    def ensure_user(self, *, email: str, phone: str, password: str) -> str:
        """Create (first run) or reuse the tagged user; set this run's throwaway password."""
        existing = self.find_user(email)
        body = {
            "email": email,
            "phone": phone,
            "password": password,
            "email_confirm": True,
            "phone_confirm": True,
            "user_metadata": {"drill": True, "tag": TAG},
        }
        if existing is None:
            resp = self.admin("POST", "/users", json=body)
        else:
            resp = self.admin("PUT", f"/users/{existing['id']}", json=body)
        if resp.status_code >= 300:
            raise RuntimeError(f"auth admin {resp.status_code}: {resp.text[:200]}")
        return str(resp.json()["id"])

    def sign_in(self, email: str, password: str) -> str:
        import httpx

        resp = httpx.post(
            f"{self.supabase_url.rstrip('/')}/auth/v1/token",
            params={"grant_type": "password"},
            headers={"apikey": self.anon_key, "Content-Type": "application/json"},
            json={"email": email, "password": password},
            timeout=30.0,
        )
        resp.raise_for_status()
        token = resp.json().get("access_token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("sign-in returned no access token")
        return token


def _call(api: Any, method: str, path: str, token: str, **kw: Any) -> Any:
    resp = api.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kw)
    if resp.status_code >= 300:
        raise RuntimeError(f"{method} {path} -> {resp.status_code}: {resp.text[:300]}")
    return resp.json() if resp.content else {}


def signed_collection_webhook(
    *, reference: str, amount_ngwee: int, token: str
) -> tuple[bytes, str]:
    """A `collection.successful` webhook body plus its Lenco signature, for the staging API only.

    Same shape and signing as Lenco: HMAC-SHA512 over the raw body, keyed by sha256(api token).
    Used because the staging Lenco sandbox answers 403 (#1185), so no real callback can arrive.
    The amount comes from our own payment row, so the API's own amount/reference checks still run.
    """
    major = (Decimal(amount_ngwee) / Decimal(100)).quantize(Decimal("0.01"))
    body = json.dumps(
        {
            "event": "collection.successful",
            "data": {
                "id": f"drill-{uuid.uuid4()}",
                "reference": reference,
                "lencoReference": f"drill-{uuid.uuid4().hex[:12]}",
                "status": "successful",
                "currency": "ZMW",
                "amount": f"{major}",
            },
        },
        separators=(",", ":"),
    ).encode("utf-8")
    key = hashlib.sha256(token.encode("utf-8")).hexdigest().encode("utf-8")
    return body, hmac.new(key, body, hashlib.sha512).hexdigest()


def make_paid_k2_order(api: Any, *, buyer: str, vendor: str, flow: str, env: dict[str, str]) -> str:
    """Vendor coupon -> buyer checkout with it -> sandbox Mobile Money paid. Returns order id."""
    now = datetime.now(UTC)
    body = coupon_body(flow, now)
    _call(api, "POST", "/vendor/coupons", vendor, json=body)
    # Fresh cart: remove any leftover line first (404 is fine).
    api.request("DELETE", f"/cart/items/{LISTING_ID}", headers={"Authorization": f"Bearer {buyer}"})
    _call(
        api,
        "POST",
        "/cart/items",
        buyer,
        json={
            "listing_id": LISTING_ID,
            "qty": 1,
            "fulfilment": "pickup",
            "pickup_location_id": LOCATION_ID,
        },
    )
    session = _call(api, "POST", "/checkout/session", buyer)
    sid = session["session_id"]
    _call(api, "POST", "/checkout/steps/contact", buyer, json={"phone": BUYER_PHONE})
    fulfil = _call(
        api,
        "POST",
        "/checkout/steps/fulfilment",
        buyer,
        json={"session_id": sid, "groups": [{"vendor_id": VENDOR_ID, "fulfilment": "pickup"}]},
    )
    totals = _call(
        api, "POST", "/checkout/steps/coupon", buyer, json={"session_id": sid, "code": body["code"]}
    )
    if totals.get("discount_ngwee") != K2_NGWEE:
        raise RuntimeError(f"coupon gave {totals.get('discount_ngwee')} ngwee off, wanted K2")
    pay = {"method": "momo", "rail": "mtn", "payer_number": MOMO_SUCCESS_NUMBER}
    _call(api, "POST", "/checkout/steps/payment", buyer, json={"session_id": sid, **pay})
    created = _call(
        api,
        "POST",
        "/orders",
        buyer,
        json={
            "session_id": sid,
            "idempotency_key": f"drill-coupon-{flow}-{uuid.uuid4()}",
            **pay,
            "groups": order_groups(fulfil),
        },
    )
    group_id = created["checkout_group_id"]
    order_id = created["orders"][0]["order_id"]
    # POST /orders only places the order; the Mobile Money charge starts here (first initiate).
    _call(
        api,
        "POST",
        "/payments/retry",
        buyer,
        json={
            "checkout_group_id": group_id,
            "payer_number": MOMO_SUCCESS_NUMBER,
            "rail": "mtn",
        },
    )
    token = env["INTERNAL_RECONCILIATION_TOKEN"]
    # Staging Lenco sandbox is unreachable (403, #1185): settle with a signed webhook instead.
    import lenco_sandbox_money_drill as drill

    if not _UUID_RE.match(str(group_id)):
        raise RuntimeError("checkout group id is not a uuid")
    row = drill.PgConn(env["SUPABASE_DB_URL"]).scalar(
        "SELECT concat(lenco_reference, '|', amount_ngwee::text) FROM public.payments "
        f"WHERE checkout_group_id = '{group_id}'::uuid "
        "ORDER BY created_at DESC LIMIT 1;"
    )
    reference, _, amount_text = (row or "").partition("|")
    if not reference or not amount_text.isdigit():
        raise RuntimeError("no payment row to settle")
    hook_body, signature = signed_collection_webhook(
        reference=reference, amount_ngwee=int(amount_text), token=env["LENCO_API_TOKEN"]
    )
    hook = api.post(
        "/webhooks/lenco",
        content=hook_body,
        headers={"X-Lenco-Signature": signature, "Content-Type": "application/json"},
    )
    if hook.status_code != 200:
        raise RuntimeError(f"staging webhook refused: HTTP {hook.status_code} {hook.text[:200]}")
    deadline = time.monotonic() + 240
    status: Any = None
    last: Any = None
    ticks: dict[str, Any] = {}
    while time.monotonic() < deadline:
        for tick in ("webhook-drain-tick",):
            resp = api.post(f"/internal/reconciliation/{tick}", headers={"X-Internal-Token": token})
            ticks[tick] = resp.text[:200]
        last = _call(api, "GET", "/payments/status", buyer, params={"group": group_id})
        status = last.get("status")
        if status == "success":
            return str(order_id)
        if status in {"failed", "expired", "cancelled"}:
            break
        time.sleep(3)
    raise RuntimeError(
        f"payment did not succeed (last status: {status}); status body: {last}; ticks: {ticks}"
    )


def order_item_id(db_url: str, order_id: str) -> str:
    import lenco_sandbox_money_drill as drill

    if not _UUID_RE.match(order_id):
        raise ValueError("not a uuid")
    value = drill.PgConn(db_url).scalar(
        f"SELECT id::text FROM public.order_items WHERE order_id = '{order_id}'::uuid LIMIT 1;"
    )
    if not value:
        raise RuntimeError("order has no items")
    return value


def run(args: argparse.Namespace) -> dict[str, Any]:
    import httpx
    import lenco_sandbox_money_drill as drill
    import money_journey

    env = dict(os.environ)
    env.setdefault("DRILL_API_BASE_URL", "http://127.0.0.1:8001")
    if os.environ.get("SUPABASE_URL") and not os.environ.get("DRILL_SUPABASE_URL"):
        env["DRILL_SUPABASE_URL"] = os.environ["SUPABASE_URL"]
    os.environ["DRILL_API_BASE_URL"] = env["DRILL_API_BASE_URL"]
    errors = check_guards(env)
    if errors:
        return {"verdict": "BLOCKED_EXTERNAL", "blockers": errors, "scenarios": []}

    api_base = env["DRILL_API_BASE_URL"].rstrip("/")
    sess = Session(
        api=None,
        supabase_url=env["SUPABASE_URL"],
        service_key=env["SUPABASE_SERVICE_ROLE_KEY"],
        anon_key=env["SUPABASE_ANON_KEY"],
    )
    password = secrets.token_urlsafe(24)
    buyer_id = sess.ensure_user(email=BUYER_EMAIL, phone=BUYER_PHONE, password=password)
    vendor_owner_id = sess.ensure_user(email=VENDOR_EMAIL, phone=VENDOR_PHONE, password=password)
    drill.PgConn(env["SUPABASE_DB_URL"]).run(
        seed_sql(buyer_id=buyer_id, vendor_owner_id=vendor_owner_id)
    )
    verify = drill.PgConn(env["SUPABASE_DB_URL"]).scalar(
        "SELECT (SELECT count(*) FROM public.vendors WHERE id = "
        f"'{VENDOR_ID}' AND status = 'active')::text || ',' || "
        f"(SELECT count(*) FROM public.vendor_listings WHERE id = '{LISTING_ID}' "
        "AND status = 'active')::text || ',' || "
        "(SELECT count(*) FROM public.vendor_locations "
        f"WHERE id = '{LOCATION_ID}')::text || ',' || "
        f"(SELECT count(*) FROM public.kyc_records WHERE id = '{KYC_ID}' "
        "AND status = 'approved')::text;"
    )
    if verify != "1,1,1,1":
        return {
            "verdict": "BLOCKED_EXTERNAL",
            "blockers": [
                "DRILL fixtures incomplete (vendor,listing,location,kyc = "
                f"{verify}); staging needs an approved KYC row, an active product and an "
                "active vendor location to copy from"
            ],
            "scenarios": [],
        }
    buyer = sess.sign_in(BUYER_EMAIL, password)
    vendor = sess.sign_in(VENDOR_EMAIL, password)

    flows = list(COUPON_FLOWS) if args.scenario == "all" else [args.scenario]
    results: list[dict[str, Any]] = []
    verdict = "PASS"
    with httpx.Client(base_url=api_base, timeout=60.0) as api:
        for flow in flows:
            entry: dict[str, Any] = {"flow": flow}
            try:
                order_id = make_paid_k2_order(api, buyer=buyer, vendor=vendor, flow=flow, env=env)
                entry["order_id"] = order_id
                child = {
                    "DRILL_BUYER_TOKEN": buyer,
                    "DRILL_VENDOR_TOKEN": vendor,
                    "DRILL_ORDER_ID": order_id,
                    "DRILL_ORDER_ITEM_ID": (
                        order_item_id(env["SUPABASE_DB_URL"], order_id) if flow == "return" else ""
                    ),
                }
                report_path = Path(args.report).with_suffix(f".{flow}.json")
                os.environ.update(child)
                code = money_journey.main(
                    [
                        "--mode",
                        "live",
                        "--scenario",
                        f"coupon_{flow}",
                        "--report",
                        str(report_path),
                    ]
                )
                entry["journey_exit"] = code
                entry["journey_report"] = str(report_path)
                if code != 0:
                    verdict = "FAIL" if code == 1 else "BLOCKED_EXTERNAL"
            except Exception as exc:  # noqa: BLE001 - one flow failing must not hide the others
                entry["error"] = str(exc)[:400]
                verdict = "FAIL"
            results.append(entry)
    return {"verdict": verdict, "blockers": [], "scenarios": results}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Staging pay leg for the K2 coupon journey")
    p.add_argument("--scenario", choices=[*COUPON_FLOWS, "all"], default="all")
    p.add_argument("--report", default="/tmp/coupon-pay-leg.json")
    args = p.parse_args(argv)
    report = run(args)
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"VERDICT: {report['verdict']}")
    for b in report["blockers"]:
        print(f"  blocked: {b}")
    for s in report["scenarios"]:
        print(f"  {s['flow']}: exit={s.get('journey_exit')} error={s.get('error', '')}")
    return {"PASS": 0, "BLOCKED_EXTERNAL": 2}.get(report["verdict"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
