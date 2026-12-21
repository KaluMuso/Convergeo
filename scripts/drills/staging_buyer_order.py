#!/usr/bin/env python3
"""STAGING-ONLY buyer-side order for a REAL listing (no coupon, no vendor writes).

Used when another thread has published a real staging listing and wants one order on it so the
vendor side can be walked in the vendor UI. Same hard guards as `coupon_pay_leg.py`.

  place:   the tagged DRILL buyer (same user the coupon pay leg reuses) carts the listing, runs
           checkout, pays with the sandbox Mobile Money success number, and the payment is
           settled with a signed webhook to the STAGING API (the staging Lenco sandbox answers
           403, #1185). Prints the order id. It never signs in as, or edits, any vendor.
  finish:  after the vendor has accepted, packed and verified the pickup PIN in the vendor UI,
           the buyer confirms receipt, the release job ticks, and the ledger for the order is
           printed (escrow, commission, vendor release). It refuses any order not owned (by
           user id) by the DRILL buyer. The release tick is global, so on staging it also
           releases any other eligible orders; that is accepted on staging.

  pin:     prints the pickup PIN from the DRILL buyer's own order detail (stdout only; a
           staging drill PIN, never write it to files or PRs). Same ownership refusal.

Usage (staging host, env from /root/vergeo5-api-staging.env):
  uv run python scripts/drills/staging_buyer_order.py place  --listing-id <uuid>
  uv run python scripts/drills/staging_buyer_order.py pin    --order-id <uuid>
  uv run python scripts/drills/staging_buyer_order.py finish --order-id <uuid>
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import time
import uuid
from pathlib import Path
from typing import Any

DRILLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DRILLS_DIR))

import coupon_pay_leg as leg  # noqa: E402

_UUID_RE = leg._UUID_RE


def buyer_seed_sql(buyer_id: str) -> str:
    """Idempotent DRILL buyer profile + role. Touches only the DRILL buyer row."""
    if not _UUID_RE.match(buyer_id):
        raise ValueError("not a uuid")
    return f"""
BEGIN;
SET LOCAL role service_role;
SET LOCAL "request.jwt.claims" = '{{"role":"service_role"}}';
INSERT INTO public.profiles (id, phone, display_name)
VALUES ('{buyer_id}', '{leg.BUYER_PHONE}', '{leg.TAG} coupon buyer')
ON CONFLICT (id) DO UPDATE SET phone = EXCLUDED.phone, display_name = EXCLUDED.display_name;
INSERT INTO public.user_roles (user_id, role) VALUES ('{buyer_id}', 'customer')
ON CONFLICT (user_id, role) DO NOTHING;
COMMIT;
"""


def require_drill_buyer_order(order_customer_id: str | None, buyer_id: str) -> None:
    """Refuse any order that is not owned, by user id, by the DRILL buyer."""
    if not order_customer_id or order_customer_id != buyer_id:
        raise leg.GuardError("order does not belong to the DRILL buyer; refusing")


def listing_lookup_sql(listing_id: str) -> str:
    """Read-only: vendor, price and one pickup location with stock, as `v|price|loc|qty`."""
    if not _UUID_RE.match(listing_id):
        raise ValueError("not a uuid")
    return (
        "SELECT concat(l.vendor_id, '|', l.price_ngwee, '|', "
        "coalesce(s.location_id::text, v.location_id::text, ''), '|', "
        "coalesce(s.stock_qty, l.stock_qty, 0)) "
        "FROM public.vendor_listings l "
        "LEFT JOIN LATERAL (SELECT ls.location_id, ls.stock_qty "
        "  FROM public.listing_location_stock ls "
        "  JOIN public.vendor_locations vl ON vl.id = ls.location_id AND vl.status = 'active' "
        "  WHERE ls.listing_id = l.id AND ls.stock_qty > 0 "
        "  ORDER BY ls.stock_qty DESC LIMIT 1) s ON true "
        "LEFT JOIN LATERAL (SELECT vl.id AS location_id FROM public.vendor_locations vl "
        "  WHERE vl.vendor_id = l.vendor_id AND vl.status = 'active' "
        "  ORDER BY vl.is_primary DESC, vl.created_at LIMIT 1) v ON true "
        f"WHERE l.id = '{listing_id}'::uuid AND l.status = 'active';"
    )


def parse_listing(row: str | None) -> tuple[str, int, str, int]:
    """Parse `vendor|price|location|qty`; raise a clear blocker when it cannot be ordered."""
    if not row:
        raise RuntimeError("listing not found or not active")
    vendor_id, price, location_id, qty = (row.split("|") + ["", "", "", ""])[:4]
    if not location_id or int(qty or 0) < 1:
        raise RuntimeError(
            "listing has no active pickup location or no stock; the vendor must add a "
            "location and stock first"
        )
    return vendor_id, int(price), location_id, int(qty)


def ledger_readout_sql(order_id: str) -> str:
    """One row per ledger transaction of the order: kind, then account kind=amount postings."""
    if not _UUID_RE.match(order_id):
        raise ValueError("not a uuid")
    return (
        "SELECT lt.kind || ': ' || string_agg(la.kind || '=' || lp.amount_ngwee::text, ', ' "
        "ORDER BY la.kind) FROM public.ledger_transactions lt "
        "JOIN public.ledger_postings lp ON lp.transaction_id = lt.id "
        "JOIN public.ledger_accounts la ON la.id = lp.account_id "
        f"WHERE lt.order_id = '{order_id}'::uuid GROUP BY lt.id, lt.kind, lt.created_at "
        "ORDER BY lt.created_at;"
    )


def clear_cart_actions(cart: dict[str, Any]) -> list[tuple[str, str]]:
    """(method, path) calls that empty the DRILL buyer's cart: every product and ticket line.

    Checkout needs one fulfilment choice per vendor group, so a leftover line from an earlier
    drill run (another vendor) would otherwise make `checkout.invalid_groups`.
    """
    calls = [("DELETE", f"/cart/items/{i['listing_id']}") for i in cart.get("items", [])]
    calls += [("DELETE", f"/cart/tickets/{t['id']}") for t in cart.get("ticket_lines", [])]
    return calls


def _rows(db: Any, sql: str) -> list[str]:
    import subprocess

    proc = subprocess.run(
        ["psql", db.dsn, "-v", "ON_ERROR_STOP=1", "-At", "-c", sql],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "psql failed")
    return [ln for ln in proc.stdout.splitlines() if ln]


def _guarded_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("DRILL_API_BASE_URL", "http://127.0.0.1:8001")
    errors = leg.check_guards(env)
    if errors:
        raise leg.GuardError("; ".join(errors))
    return env


def _buyer_session(env: dict[str, str]) -> tuple[str, str]:
    """Ensure the DRILL buyer exists and sign in. Returns (buyer user id, access token)."""
    import lenco_sandbox_money_drill as drill

    sess = leg.Session(
        api=None,
        supabase_url=env["SUPABASE_URL"],
        service_key=env["SUPABASE_SERVICE_ROLE_KEY"],
        anon_key=env["SUPABASE_ANON_KEY"],
    )
    password = secrets.token_urlsafe(24)
    buyer_id = sess.ensure_user(email=leg.BUYER_EMAIL, phone=leg.BUYER_PHONE, password=password)
    drill.PgConn(env["SUPABASE_DB_URL"]).run(buyer_seed_sql(buyer_id))
    return buyer_id, sess.sign_in(leg.BUYER_EMAIL, password)


def place(env: dict[str, str], listing_id: str) -> dict[str, Any]:
    import httpx
    import lenco_sandbox_money_drill as drill

    db = drill.PgConn(env["SUPABASE_DB_URL"])
    vendor_id, price, location_id, _qty = parse_listing(db.scalar(listing_lookup_sql(listing_id)))
    _buyer_id, buyer = _buyer_session(env)
    base = env["DRILL_API_BASE_URL"].rstrip("/")
    with httpx.Client(base_url=base, timeout=60.0) as api:
        for method, path in clear_cart_actions(leg._call(api, "GET", "/cart", buyer)):
            leg._call(api, method, path, buyer)
        leg._call(
            api, "POST", "/cart/items", buyer,
            json={"listing_id": listing_id, "qty": 1, "fulfilment": "pickup",
                  "pickup_location_id": location_id},
        )  # fmt: skip
        sid = leg._call(api, "POST", "/checkout/session", buyer)["session_id"]
        leg._call(api, "POST", "/checkout/steps/contact", buyer, json={"phone": leg.BUYER_PHONE})
        fulfil = leg._call(
            api, "POST", "/checkout/steps/fulfilment", buyer,
            json={"session_id": sid, "groups": [{"vendor_id": vendor_id, "fulfilment": "pickup"}]},
        )  # fmt: skip
        pay = {"method": "momo", "rail": "mtn", "payer_number": leg.MOMO_SUCCESS_NUMBER}
        leg._call(api, "POST", "/checkout/steps/payment", buyer, json={"session_id": sid, **pay})
        created = leg._call(
            api, "POST", "/orders", buyer,
            json={"session_id": sid, "idempotency_key": f"drill-buyer-{uuid.uuid4()}", **pay,
                  "groups": leg.order_groups(fulfil)},
        )  # fmt: skip
        group_id = created["checkout_group_id"]
        order_id = created["orders"][0]["order_id"]
        leg._call(
            api, "POST", "/payments/retry", buyer,
            json={"checkout_group_id": group_id, "payer_number": leg.MOMO_SUCCESS_NUMBER,
                  "rail": "mtn"},
        )  # fmt: skip
        if not _UUID_RE.match(str(group_id)):
            raise RuntimeError("checkout group id is not a uuid")
        row = db.scalar(
            "SELECT concat(lenco_reference, '|', amount_ngwee::text) FROM public.payments "
            f"WHERE checkout_group_id = '{group_id}'::uuid ORDER BY created_at DESC LIMIT 1;"
        )
        reference, _, amount = (row or "").partition("|")
        if not reference or not amount.isdigit():
            raise RuntimeError("no payment row to settle")
        body, sig = leg.signed_collection_webhook(
            reference=reference, amount_ngwee=int(amount), token=env["LENCO_API_TOKEN"]
        )
        hook = api.post(
            "/webhooks/lenco", content=body,
            headers={"X-Lenco-Signature": sig, "Content-Type": "application/json"},
        )  # fmt: skip
        if hook.status_code != 200:
            raise RuntimeError(f"staging webhook refused: HTTP {hook.status_code}")
        token = env["INTERNAL_RECONCILIATION_TOKEN"]
        deadline = time.monotonic() + 240
        status: Any = None
        while time.monotonic() < deadline:
            api.post(
                "/internal/reconciliation/webhook-drain-tick", headers={"X-Internal-Token": token}
            )
            status = leg._call(api, "GET", "/payments/status", buyer, params={"group": group_id})
            if status.get("status") == "success":
                return {"order_id": str(order_id), "checkout_group_id": str(group_id),
                        "amount_ngwee": int(amount), "listing_price_ngwee": price}  # fmt: skip
            if status.get("status") in {"failed", "expired", "cancelled"}:
                break
            time.sleep(3)
    raise RuntimeError(f"payment did not succeed (last status: {status})")


def pin(env: dict[str, str], order_id: str) -> dict[str, Any]:
    """Read the pickup PIN from the DRILL buyer's own order detail (stdout only, never stored)."""
    import httpx
    import lenco_sandbox_money_drill as drill

    if not _UUID_RE.match(order_id):
        raise ValueError("order id is not a uuid")
    db = drill.PgConn(env["SUPABASE_DB_URL"])
    buyer_id, buyer = _buyer_session(env)
    owner = db.scalar(f"SELECT customer_id::text FROM public.orders WHERE id = '{order_id}'::uuid;")
    require_drill_buyer_order(owner, buyer_id)
    with httpx.Client(base_url=env["DRILL_API_BASE_URL"].rstrip("/"), timeout=60.0) as api:
        detail = leg._call(api, "GET", f"/account/orders/{order_id}", buyer)
    value = str((detail.get("pickup") or {}).get("pin") or "")
    if not value:
        raise RuntimeError("no pickup PIN yet; the vendor must mark the order ready first")
    return {"order_id": order_id, "pickup_pin": value}


def finish(env: dict[str, str], order_id: str) -> dict[str, Any]:
    import httpx
    import lenco_sandbox_money_drill as drill

    if not _UUID_RE.match(order_id):
        raise ValueError("order id is not a uuid")
    db = drill.PgConn(env["SUPABASE_DB_URL"])
    buyer_id, buyer = _buyer_session(env)
    owner = db.scalar(f"SELECT customer_id::text FROM public.orders WHERE id = '{order_id}'::uuid;")
    require_drill_buyer_order(owner, buyer_id)
    if not env.get("INTERNAL_RELEASE_JOB_TOKEN", "").strip():
        raise leg.GuardError("INTERNAL_RELEASE_JOB_TOKEN missing")
    with httpx.Client(base_url=env["DRILL_API_BASE_URL"].rstrip("/"), timeout=60.0) as api:
        leg._call(api, "POST", f"/orders/{order_id}/confirm-received", buyer)
        tick = api.post(
            "/internal/release-job/tick",
            headers={"X-Internal-Token": env.get("INTERNAL_RELEASE_JOB_TOKEN", "")},
        )
    status = db.scalar(f"SELECT status FROM public.orders WHERE id = '{order_id}'::uuid;")
    return {"order_id": order_id, "order_status": status, "release_tick": tick.text[:200],
            "ledger": _rows(db, ledger_readout_sql(order_id))}  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Staging buyer-side order on a real listing")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("place").add_argument("--listing-id", required=True)
    sub.add_parser("finish").add_argument("--order-id", required=True)
    sub.add_parser("pin").add_argument("--order-id", required=True)
    args = p.parse_args(argv)
    try:
        env = _guarded_env()
        if args.cmd == "place":
            out = place(env, args.listing_id)
        elif args.cmd == "pin":
            out = pin(env, args.order_id)
        else:
            out = finish(env, args.order_id)
    except leg.GuardError as exc:
        print(f"BLOCKED: {exc}")
        return 2
    except (RuntimeError, ValueError) as exc:
        print(f"FAILED: {str(exc)[:400]}")
        return 1
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
