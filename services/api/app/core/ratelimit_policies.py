"""Central rate-limit policy registry + startup coverage gate.

This module sits ON TOP of ``app.core.ratelimit`` (the enforcement primitive —
``bump_rate_counter`` / ``raise_rate_limited``). It does **not** re-implement
enforcement. Instead it provides:

1. A declarative ``POLICIES`` registry: every mutating route (POST/PUT/PATCH/
   DELETE) MUST declare a :class:`RateLimitPolicy` here, keyed by a stable route
   id ``"{METHOD} {path_template}"``.
2. :func:`assert_all_mutating_routes_covered` — walked once at app startup. It
   enumerates every mutating route in the live FastAPI route table, subtracts an
   EXPLICIT, documented exemption allowlist (webhooks only — see
   ``EXEMPT_ROUTE_IDS``), and raises if any mutating route is not registered.
   A new unregistered mutating route therefore fails CI immediately.

The registry is the single declarative source of truth; routers that do not
bump inline mount :func:`enforce_registered_policy` on their
``APIRouter(dependencies=...)``. Existing bespoke per-route enforcement
continues to call the ``ratelimit`` primitive. :func:`policy_for` remains the
lookup helper for method + path.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta

import jwt
from fastapi import Request
from starlette.routing import Route

from app.core.auth import get_current_user
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.services.analytics.client_key import trusted_client_key
from app.settings import get_settings

logger = logging.getLogger(__name__)

GUEST_CART_COOKIE = "vergeo_guest_cart"  # keep in sync with routers/cart.py
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True, slots=True)
class RateLimitPolicy:
    """Declarative rate-limit for one route.

    ``scope`` is the counter bucket passed to ``bump_rate_counter``; ``limit``
    is the max requests inside ``window``.
    """

    scope: str
    limit: int
    window: timedelta


# --- Policy tiers -----------------------------------------------------------
# Reusable tiers keep the registry declarative and reviewable. Windows are
# per-minute unless a longer burst window is warranted.
STANDARD_WRITE = RateLimitPolicy(scope="write_standard", limit=60, window=timedelta(minutes=1))
SENSITIVE_WRITE = RateLimitPolicy(scope="write_sensitive", limit=10, window=timedelta(minutes=1))
PAYMENT_WRITE = RateLimitPolicy(scope="write_payment", limit=20, window=timedelta(minutes=1))
# Cart and checkout-step routes are hit many times per page load (the cart page
# alone makes ~9 calls) and each route now has its own bucket, so they get
# higher per-route ceilings than the generic tier.
CART_WRITE = RateLimitPolicy(scope="write_cart", limit=120, window=timedelta(minutes=1))
CHECKOUT_STEP_WRITE = RateLimitPolicy(
    scope="write_checkout_step", limit=40, window=timedelta(minutes=1)
)
ADMIN_WRITE = RateLimitPolicy(scope="write_admin", limit=120, window=timedelta(minutes=1))
# Internal cron/n8n ticks are called by trusted schedulers on a shared secret;
# they get a generous machine-to-machine ceiling rather than a human one.
INTERNAL_CRON = RateLimitPolicy(scope="internal_cron", limit=240, window=timedelta(minutes=1))
# WAHA vendor intake (D35 Lane 2). Deliberately NOT added to EXEMPT_ROUTE_IDS:
# the two exemptions there exist to tolerate retries from EXTERNAL providers we
# do not control (Lenco, Meta). Lane 2 posts from our own isolated host, so
# rate-limiting it costs us nothing and bounds the damage if that host is ever
# compromised or misconfigured into a loop. Sized for a human vendor's messages,
# not machine traffic.
WAHA_INTAKE_WEBHOOK = RateLimitPolicy(
    scope="webhook_waha_intake", limit=60, window=timedelta(minutes=1)
)
# M17-P02 Cloudinary transcode callback. A policy rather than a third
# EXEMPT_ROUTE_IDS entry: the exemptions exist for providers whose retries we
# must never drop on OUR failure (Lenco money, Meta delivery). A transcode
# notification is recoverable — the clip simply waits in `screening` and the
# vendor can retry — so it gets a ceiling. Sized well above any real eager
# batch so a legitimate burst is never the thing that trips it.
CLOUDINARY_WEBHOOK = RateLimitPolicy(
    scope="webhook_cloudinary", limit=120, window=timedelta(minutes=1)
)

# Public, unauthenticated telemetry beacon (navigator.sendBeacon). Higher ceiling than
# human writes — a batch fires ~once per page-session — and enforcement is fail-open, so a
# limiter outage never drops analytics. Enforced in routers/analytics_collect.py — with
# feature flag analytics_v2_collect ON the endpoint instead uses the in-process
# token buckets there (no DB write per beacon; per worker, see plan §R-C).
PUBLIC_BEACON = RateLimitPolicy(
    scope="analytics_collect_ip", limit=120, window=timedelta(minutes=1)
)
# Signed-in sign-in link (POST /analytics/identify): fires once per v2 session after login.
# Keyed per user and enforced fail-open in routers/analytics_identify.py.
ANALYTICS_IDENTIFY = RateLimitPolicy(
    scope="analytics_identify_user", limit=20, window=timedelta(minutes=1)
)
# Public browser error beacon from Next.js error boundaries (navigator.sendBeacon).
TELEMETRY_FRONTEND_ERRORS = RateLimitPolicy(
    scope="telemetry_frontend_errors_ip", limit=60, window=timedelta(minutes=1)
)
# Public listing impression / PDP view beacons. High ceiling; enforced fail-open.
TELEMETRY_VIEWS = RateLimitPolicy(
    scope="telemetry_views_ip", limit=240, window=timedelta(minutes=1)
)

# Public discovery reads (home BFF / popular / trending). GETs are outside the
# mutating coverage gate — ceiling is enforced in-router (routers/discovery.py)
# with the same scope/limit as this documented tier.
PUBLIC_DISCOVERY_READ = RateLimitPolicy(
    scope="discovery_read_ip", limit=60, window=timedelta(minutes=1)
)


# Public shop directory reads (GET /directory, /directory/{slug}, /directory/{slug}/elsewhere).
# Hardening: each list call scans every active shop, so a per-IP ceiling is enforced in-router
# (routers/directory.py). Reuses the registered `discovery_read_ip` scope under a
# "directory:" key prefix (separate bucket, no migration). The ceiling is generous because
# server-rendered pages reach the API from shared hosting addresses; enforcement is fail-open.
PUBLIC_DIRECTORY_READ = RateLimitPolicy(
    scope="discovery_read_ip", limit=240, window=timedelta(minutes=1)
)


# --- Exemption allowlist (EXPLICIT + documented — no silent gaps) -----------
# Only inbound provider webhooks are exempt: they are signature-verified and
# idempotent, and Lenco retries them (30min x 24h). Rate-limiting them would
# drop legitimate provider retries. Health/readiness probes are GET-only and so
# are never in the mutating set to begin with. Nothing else may be added here
# without a written rationale.
EXEMPT_ROUTE_IDS: frozenset[str] = frozenset(
    {
        "POST /webhooks/lenco",
        "POST /webhooks/whatsapp",
    }
)


# --- The registry: every mutating route MUST appear here (or be exempt) ------
# Keyed by "{METHOD} {path_template}". Generated from the complete batch-2
# route set (M11-P05 job-completion + M15-P07 invoices merged) and asserted at
# startup. Adding a mutating route without an entry here fails the sweep.
POLICIES: dict[str, RateLimitPolicy] = {
    "DELETE /account/addresses/{address_id}": STANDARD_WRITE,
    "DELETE /admin/translations/overrides": ADMIN_WRITE,
    "DELETE /cart/items/{listing_id}": CART_WRITE,
    "DELETE /merch/slots/{slot_id}": ADMIN_WRITE,
    # Admin-governed home feed + advertising (admin sub-router, un-prefixed keys).
    "POST /admin/vendors/{vendor_id}/listing-pack": ADMIN_WRITE,
    "POST /admin/vendors/{vendor_id}/listing-pack/preview": ADMIN_WRITE,
    "POST /home-feed/sections": ADMIN_WRITE,
    "PATCH /home-feed/sections/{section_id}": ADMIN_WRITE,
    "DELETE /home-feed/sections/{section_id}": ADMIN_WRITE,
    "POST /home-feed/sections/reorder": ADMIN_WRITE,
    "POST /ads/placements": ADMIN_WRITE,
    "PATCH /ads/placements/{placement_id}": ADMIN_WRITE,
    "POST /ads/placements/{placement_id}/transition": ADMIN_WRITE,
    # Admin category manager (admin_taxonomy.py). Image signing mints Cloudinary slots.
    "POST /catalog/taxonomy": ADMIN_WRITE,
    "POST /catalog/taxonomy/image/sign": SENSITIVE_WRITE,
    "POST /catalog/taxonomy/{umbrella}/reorder": ADMIN_WRITE,
    "PATCH /catalog/taxonomy/{umbrella}/{node_id}": ADMIN_WRITE,
    "POST /catalog/taxonomy/{umbrella}/{node_id}/status": ADMIN_WRITE,
    "POST /catalog/taxonomy/{umbrella}/{node_id}/move": ADMIN_WRITE,
    "DELETE /catalog/taxonomy/{umbrella}/{node_id}": ADMIN_WRITE,
    "POST /catalog/listings/{entity_id}/moderate": ADMIN_WRITE,
    "POST /catalog/listings/{entity_id}/restore": ADMIN_WRITE,
    "PATCH /catalog/listings/{entity_id}": ADMIN_WRITE,
    "POST /catalog/services/{entity_id}/moderate": ADMIN_WRITE,
    "POST /catalog/services/{entity_id}/restore": ADMIN_WRITE,
    "PATCH /catalog/services/{entity_id}": ADMIN_WRITE,
    "POST /catalog/events/{entity_id}/moderate": ADMIN_WRITE,
    "POST /catalog/events/{entity_id}/restore": ADMIN_WRITE,
    "PATCH /catalog/events/{entity_id}": ADMIN_WRITE,
    "POST /catalog/vendors/{entity_id}/moderate": ADMIN_WRITE,
    "POST /catalog/vendors/{entity_id}/restore": ADMIN_WRITE,
    "PATCH /catalog/vendors/{entity_id}": ADMIN_WRITE,
    # Public ad impression/click beacon; fail-open, enforced in routers/home_feed.py.
    "POST /home/ads/events": TELEMETRY_VIEWS,
    "DELETE /organiser/ticket-types/{ticket_type_id}": STANDARD_WRITE,
    "DELETE /vendor/listings/{listing_id}": STANDARD_WRITE,
    "DELETE /vendor/listings/{listing_id}/images/{image_id}": STANDARD_WRITE,
    "PATCH /account/addresses/{address_id}": STANDARD_WRITE,
    "PATCH /account/onboarding": STANDARD_WRITE,
    "PATCH /account/preferences": STANDARD_WRITE,
    "PATCH /account/profile": STANDARD_WRITE,
    "PATCH /cart/items/{listing_id}": CART_WRITE,
    "PATCH /config/categories/{category_id}": ADMIN_WRITE,
    # Admin category icon / banner / banner copy (20261128190000).
    "PUT /config/categories/{category_id}/presentation": ADMIN_WRITE,
    "DELETE /config/categories/{category_id}/presentation": ADMIN_WRITE,
    # Service/event slug taxonomy presentation (20261129180000).
    "PUT /config/taxonomy/{umbrella}/{category_slug}/presentation": ADMIN_WRITE,
    "DELETE /config/taxonomy/{umbrella}/{category_slug}/presentation": ADMIN_WRITE,
    "POST /config/category-media/sign": ADMIN_WRITE,
    "POST /config/categories/ai/{category_id}/generate-images": SENSITIVE_WRITE,
    "POST /config/categories/ai/{category_id}/adopt-image": ADMIN_WRITE,
    "POST /config/categories/ai/{category_id}/suggest-copy": SENSITIVE_WRITE,
    "POST /config/categories/ai/{category_id}/translate-copy": SENSITIVE_WRITE,
    "POST /ai-assist/suggest": SENSITIVE_WRITE,
    "POST /ai-assist/reset-text-kill": ADMIN_WRITE,
    "POST /ai-assist/suggestions/{suggestion_id}/decision": ADMIN_WRITE,
    "POST /vendor/ai-assist/suggest": SENSITIVE_WRITE,
    "POST /vendor/ai-media/photo-listing": SENSITIVE_WRITE,
    "POST /vendor/ai-media/illustration": SENSITIVE_WRITE,
    "POST /vendor/ai-media/illustration/{suggestion_id}/accept": SENSITIVE_WRITE,
    "POST /vendor/ai-assist/suggestions/{suggestion_id}/decision": STANDARD_WRITE,
    "PATCH /config/commissions/{category_key}": ADMIN_WRITE,
    "PATCH /config/delivery-zones/{zone_key}": ADMIN_WRITE,
    "PATCH /config/flags/{flag}": ADMIN_WRITE,
    "PUT /config/busy-mode": ADMIN_WRITE,
    "PUT /config/platform-tpin": ADMIN_WRITE,
    # Courier dispatch v1 (admin_dispatch.py). The handover-code endpoint is
    # SENSITIVE (brute-force surface) and additionally enforces a tighter
    # per-admin ceiling in-router plus a per-dispatch lockout in the service.
    "PATCH /dispatch/couriers/{courier_id}": ADMIN_WRITE,
    "POST /dispatch/couriers": ADMIN_WRITE,
    "POST /dispatch/requests": ADMIN_WRITE,
    "POST /dispatch/requests/{dispatch_id}/handover": SENSITIVE_WRITE,
    "POST /dispatch/requests/{dispatch_id}/notify": ADMIN_WRITE,
    "POST /dispatch/requests/{dispatch_id}/transition": ADMIN_WRITE,
    # Logistics phase 1: combined delivered + cash (code attempts: per-admin
    # ceiling in-router + per-dispatch lockout), return ack, cost, remittances.
    "POST /dispatch/requests/{dispatch_id}/complete": SENSITIVE_WRITE,
    "POST /dispatch/requests/{dispatch_id}/returned": ADMIN_WRITE,
    "PATCH /dispatch/requests/{dispatch_id}/cost": ADMIN_WRITE,
    "POST /logistics/cash/remittances": PAYMENT_WRITE,
    # Pay at the door (flag pay_at_door). Prompts move money: PAYMENT_WRITE, plus
    # the per-dispatch attempt cap (pay_at_door_max_attempts) in the service.
    "POST /dispatch/requests/{dispatch_id}/door-payment/arrived": ADMIN_WRITE,
    "POST /dispatch/requests/{dispatch_id}/door-payment/request": PAYMENT_WRITE,
    "POST /dispatch/requests/{dispatch_id}/door-payment/poll": ADMIN_WRITE,
    "POST /dispatch/requests/{dispatch_id}/door-payment/cash": SENSITIVE_WRITE,
    "POST /dispatch/door-payment/exceptions/{exception_id}/resolve": SENSITIVE_WRITE,
    "POST /account/orders/{order_id}/door-payment": PAYMENT_WRITE,
    "POST /account/orders/{order_id}/door-payment/poll": PAYMENT_WRITE,
    "PATCH /logistics/rain-mode": ADMIN_WRITE,
    "PATCH /logistics/area-pricing": ADMIN_WRITE,
    "PUT /logistics/area-pricing/settings": ADMIN_WRITE,
    "PATCH /logistics/area-distances/{from_area}/{to_area}": ADMIN_WRITE,
    "PATCH /config/platform/{key}": ADMIN_WRITE,
    "PATCH /merch/slots/{slot_id}": ADMIN_WRITE,
    "PATCH /organiser/events/{event_id}": STANDARD_WRITE,
    "PATCH /organiser/ticket-types/{ticket_type_id}": STANDARD_WRITE,
    "PATCH /vendor/intake/sessions/{session_id}/draft": STANDARD_WRITE,
    "PATCH /vendor/listings/{listing_id}": STANDARD_WRITE,
    "POST /vendor/listings/bulk-price/apply": STANDARD_WRITE,
    "POST /vendor/listings/bulk-price/preview": STANDARD_WRITE,
    "PATCH /vendor/listings/{listing_id}/images/reorder": STANDARD_WRITE,
    "PATCH /vendor/listings/{listing_id}/stock": STANDARD_WRITE,
    "PATCH /vendor/profile": STANDARD_WRITE,
    "PUT /vendor/profile/tpin": STANDARD_WRITE,
    "PUT /vendor/orders/{order_id}/smart-invoice-no": STANDARD_WRITE,
    # Shop-wide free-delivery terms (money-adjacent). Enforced in-router
    # (vendor_delivery._limit), keyed by user.
    "PATCH /vendor/delivery-terms": SENSITIVE_WRITE,
    "PATCH /vendor/services/{service_id}": STANDARD_WRITE,
    "POST /account/addresses": STANDARD_WRITE,
    "POST /account/delete": SENSITIVE_WRITE,
    "POST /account/export": SENSITIVE_WRITE,
    "PUT /account/consents/delivery-partner": STANDARD_WRITE,
    "POST /account/recently-viewed": STANDARD_WRITE,
    "POST /account/tickets/{ticket_id}/cancel": PAYMENT_WRITE,
    "POST /account/tickets/{ticket_id}/reschedule-opt-out": PAYMENT_WRITE,
    "POST /account/event-team/accept": SENSITIVE_WRITE,
    "PUT /account/wishlist": STANDARD_WRITE,
    "POST /admin/ai-spend/reset-kill-switch": ADMIN_WRITE,
    "POST /config/vendor-commission-overrides": SENSITIVE_WRITE,
    "POST /config/vendor-commission-overrides/{override_id}/revoke": SENSITIVE_WRITE,
    "POST /admin/business/{buyer_id}/reject": ADMIN_WRITE,
    "POST /admin/business/{buyer_id}/verify": ADMIN_WRITE,
    "POST /admin/echo": ADMIN_WRITE,
    "PUT /vendors/{vendor_id}/whatsapp-number": ADMIN_WRITE,
    "DELETE /vendors/{vendor_id}/whatsapp-number": ADMIN_WRITE,
    "POST /admin/roles": ADMIN_WRITE,
    "PATCH /admin/roles/{key}": ADMIN_WRITE,
    "DELETE /admin/roles/{key}": ADMIN_WRITE,
    "PUT /admin/roles/{key}/users/{user_id}": ADMIN_WRITE,
    "DELETE /admin/roles/{key}/users/{user_id}": ADMIN_WRITE,
    "POST /admin/events/{event_id}/high-value-verify": ADMIN_WRITE,
    "POST /admin/event-sponsors/{event_id}/review": ADMIN_WRITE,
    "POST /admin/event-advance-debts/repayments": PAYMENT_WRITE,
    # 2026-11 governance: scoped operator tools and admin account lifecycle.
    "PATCH /admin/services/{service_id}/status": ADMIN_WRITE,
    "POST /admin/rfq/jobs/{job_id}/close": ADMIN_WRITE,
    "POST /admin/events/{event_id}/unpublish": ADMIN_WRITE,
    "POST /admin/events/{event_id}/cancel": SENSITIVE_WRITE,
    "POST /admin/disputes/{dispute_id}/notes": ADMIN_WRITE,
    "POST /admin/accounts/{user_id}/deactivate": SENSITIVE_WRITE,
    "POST /admin/orders/{order_id}/cod/confirm-collection": PAYMENT_WRITE,
    "POST /admin/orders/{order_id}/cod/confirm-phone": ADMIN_WRITE,
    "POST /admin/orders/{order_id}/cod/phone-no-answer": ADMIN_WRITE,
    "POST /admin/orders/{order_id}/cod/undo-confirm-phone": ADMIN_WRITE,
    "POST /admin/orders/{order_id}/cod/refuse-collection": PAYMENT_WRITE,
    "POST /analytics/collect": PUBLIC_BEACON,
    "POST /analytics/identify": ANALYTICS_IDENTIFY,
    "POST /ask": STANDARD_WRITE,
    "POST /auth/guard/otp-quota": SENSITIVE_WRITE,
    "POST /beta/feedback": STANDARD_WRITE,
    "POST /beta/invites": ADMIN_WRITE,
    "POST /beta/redeem": SENSITIVE_WRITE,
    "POST /business/apply": SENSITIVE_WRITE,
    "POST /cart/items": CART_WRITE,
    "POST /cart/items/{listing_id}/save-for-later": CART_WRITE,
    "POST /cart/merge": CART_WRITE,
    "POST /cart/reorder/{order_id}": SENSITIVE_WRITE,
    "POST /cart/revalidate": CART_WRITE,
    "POST /cart/rfq/{rfq_id}/accept": CART_WRITE,
    # Unified cart: event-ticket lines (the price is resolved server-side).
    "POST /cart/tickets": CART_WRITE,
    "DELETE /cart/tickets/{line_id}": CART_WRITE,
    "POST /checkout/session": PAYMENT_WRITE,
    "POST /checkout/steps/contact": CHECKOUT_STEP_WRITE,
    "POST /checkout/steps/contact/phone-otp": SENSITIVE_WRITE,
    "POST /checkout/steps/fulfilment": CHECKOUT_STEP_WRITE,
    "POST /checkout/steps/payment": PAYMENT_WRITE,
    "POST /config/categories/reorder": ADMIN_WRITE,
    "POST /disputes/orders/{order_id}": STANDARD_WRITE,
    "POST /disputes/vendor/orders/{order_id}/evidence/sign": SENSITIVE_WRITE,
    "POST /disputes/{dispute_id}/decide": ADMIN_WRITE,
    "POST /disputes/{dispute_id}/escalate": STANDARD_WRITE,
    "POST /disputes/{dispute_id}/resolve": STANDARD_WRITE,
    "POST /disputes/{dispute_id}/respond": STANDARD_WRITE,
    # R02-P13b enquiry threads (D37). Thread creation is SENSITIVE — free text
    # aimed at a vendor is the spam surface; replies/close ride STANDARD. The
    # tighter per-user hourly ceilings (10 threads/h, 60 messages/h) are
    # enforced in-router via bump_rate_counter; these entries declare the
    # per-minute envelope the coverage gate requires.
    "POST /enquiries": SENSITIVE_WRITE,
    "POST /enquiries/{thread_id}/close": STANDARD_WRITE,
    "POST /enquiries/{thread_id}/messages": SENSITIVE_WRITE,
    "POST /events/{slug}/access/unlock": SENSITIVE_WRITE,
    "POST /rfq": SENSITIVE_WRITE,
    "POST /rfq/{thread_id}/messages": SENSITIVE_WRITE,
    "POST /rfq/{thread_id}/quote": SENSITIVE_WRITE,
    "POST /rfq/{thread_id}/reject": STANDARD_WRITE,
    # Customer listing-report intake (AUTH_ANY). In-router ceilings are tighter
    # (10/user/min + 30/IP/min); this declares the coverage-gate envelope.
    "POST /flags/report": SENSITIVE_WRITE,
    "POST /flags/{flag_id}/dismiss": ADMIN_WRITE,
    "POST /flags/{flag_id}/escalate-suspend": ADMIN_WRITE,
    "POST /flags/{flag_id}/remove": ADMIN_WRITE,
    "POST /flags/{flag_id}/unpublish": ADMIN_WRITE,
    "POST /flags/{flag_id}/warn-vendor": ADMIN_WRITE,
    "POST /webhooks/cloudinary": CLOUDINARY_WEBHOOK,
    "POST /webhooks/waha-intake": WAHA_INTAKE_WEBHOOK,
    "POST /internal/analytics/retention-tick": INTERNAL_CRON,
    "POST /internal/analytics/v2-retention-tick": INTERNAL_CRON,
    "POST /internal/analytics/rollup-tick": INTERNAL_CRON,
    "POST /internal/digest": INTERNAL_CRON,
    "POST /internal/points/sweep": INTERNAL_CRON,
    "POST /internal/vendor-digest/weekly": INTERNAL_CRON,
    "POST /internal/dispatch/tick": INTERNAL_CRON,
    "POST /internal/reconciliation/door-poll-tick": INTERNAL_CRON,
    "POST /internal/dispatch/web-push-tick": INTERNAL_CRON,
    "POST /internal/embeddings/tick": INTERNAL_CRON,
    "POST /internal/event-release/tick": INTERNAL_CRON,
    "POST /internal/event-refund-jobs/tick": INTERNAL_CRON,
    "POST /internal/event-advance-debts/tick": INTERNAL_CRON,
    "POST /internal/event-recurrence/tick": INTERNAL_CRON,
    "POST /internal/funnel/abandon-tick": INTERNAL_CRON,
    # M18-P07 WAHA intake operations. Three separate sweeps rather than one
    # "tick": an operator can disable retention purging without also disabling
    # session expiry, and a failure in one does not stall the others.
    "POST /internal/intake/expire-sessions": INTERNAL_CRON,
    "POST /internal/intake/purge-links": INTERNAL_CRON,
    "POST /internal/intake/purge-messages": INTERNAL_CRON,
    "POST /internal/job-completion/auto-confirm": INTERNAL_CRON,
    "POST /internal/jobs/expire-tick": INTERNAL_CRON,
    "POST /internal/jobs/expire-quotes-tick": INTERNAL_CRON,
    "POST /internal/n8n/abandoned-carts/tick": INTERNAL_CRON,
    "POST /internal/n8n/dispatch-stale/tick": INTERNAL_CRON,
    "POST /internal/logistics/sla-watch/tick": INTERNAL_CRON,
    "POST /internal/n8n/kyc-stalled/tick": INTERNAL_CRON,
    "POST /internal/n8n/low-stock/tick": INTERNAL_CRON,
    "POST /internal/n8n/payout-failures/tick": INTERNAL_CRON,
    "POST /internal/n8n/onboarding-nudges/tick": INTERNAL_CRON,
    "POST /internal/n8n/preferred-badge/tick": INTERNAL_CRON,
    "POST /internal/n8n/review-requests/tick": INTERNAL_CRON,
    "POST /internal/n8n/stale-listings/tick": INTERNAL_CRON,
    "POST /internal/order-jobs/auto-confirm": INTERNAL_CRON,
    "POST /internal/order-jobs/auto-release": INTERNAL_CRON,
    "POST /internal/order-jobs/cancel-unpaid": INTERNAL_CRON,
    "POST /internal/order-jobs/expire-unaccepted": INTERNAL_CRON,
    "POST /internal/order-jobs/cancel-unanswered": INTERNAL_CRON,
    "POST /internal/order-jobs/refund-late-collections": INTERNAL_CRON,
    "POST /internal/payment-sweeper/tick": INTERNAL_CRON,
    "POST /internal/payouts/execute": INTERNAL_CRON,
    "POST /internal/payouts/retry": INTERNAL_CRON,
    "POST /internal/payouts/tick": INTERNAL_CRON,
    "POST /internal/privacy/export-purge-tick": INTERNAL_CRON,
    "POST /internal/privacy/whatsapp-inbound-purge-tick": INTERNAL_CRON,
    "POST /internal/reconciliation/daily-report": INTERNAL_CRON,
    "POST /internal/reconciliation/poll-tick": INTERNAL_CRON,
    "POST /internal/reconciliation/webhook-drain-tick": INTERNAL_CRON,
    "POST /internal/release-job/tick": INTERNAL_CRON,
    "POST /internal/review-aggregate/tick": INTERNAL_CRON,
    "POST /internal/retention/alerts-tick": INTERNAL_CRON,
    # Retention (customer-owned saved searches / listing alerts; enforced in-router).
    "POST /me/saved-searches": STANDARD_WRITE,
    "PATCH /me/saved-searches/{search_id}": STANDARD_WRITE,
    "DELETE /me/saved-searches/{search_id}": STANDARD_WRITE,
    "POST /me/listing-alerts": STANDARD_WRITE,
    "DELETE /me/listing-alerts/{alert_id}": STANDARD_WRITE,
    # Signed link in alert emails, per IP. Mail providers POST for many people from one
    # address, so it uses the standard ceiling, not the sensitive one.
    "POST /alerts/unsubscribe": STANDARD_WRITE,
    # Product Q&A free text — SENSITIVE like comments.
    "POST /products/{slug}/questions": SENSITIVE_WRITE,
    "POST /questions/{question_id}/answers": SENSITIVE_WRITE,
    "POST /questions/{question_id}/review": SENSITIVE_WRITE,
    "POST /qa/{kind}/{item_id}/flag": SENSITIVE_WRITE,
    # Admin flash deals + Q&A moderation (admin sub-router, un-prefixed keys).
    "POST /flash-deals": ADMIN_WRITE,
    "PATCH /flash-deals/{deal_id}": ADMIN_WRITE,
    "POST /qa/{kind}/{item_id}/moderate": ADMIN_WRITE,
    "POST /internal/sentry-test": INTERNAL_CRON,
    "POST /internal/stock-sweeper/tick": INTERNAL_CRON,
    "POST /internal/sweepers/cart-reservations": INTERNAL_CRON,
    "POST /internal/sweepers/clip-callbacks": INTERNAL_CRON,
    "POST /internal/sweepers/daily-summary": INTERNAL_CRON,
    "POST /internal/sweepers/escrow": INTERNAL_CRON,
    "POST /internal/sweepers/expired-licences": INTERNAL_CRON,
    "POST /internal/tickets/issue-tick": INTERNAL_CRON,
    "POST /internal/tickets/release-tick": INTERNAL_CRON,
    "POST /jobs": STANDARD_WRITE,
    "POST /jobs/{job_id}/cancel": STANDARD_WRITE,
    "POST /jobs/{job_id}/complete": STANDARD_WRITE,
    "POST /jobs/{job_id}/confirm": STANDARD_WRITE,
    "POST /jobs/{job_id}/quotes": STANDARD_WRITE,
    "POST /jobs/{job_id}/quotes/{quote_id}/accept": STANDARD_WRITE,
    # M18-P06 admin intake review. Keyed un-prefixed like the other /admin
    # sub-routers (see /flags, /kyc): the coverage walker sees a mounted
    # sub-router's own paths. One session per call by design — there is no bulk
    # variant to rate-limit because there is no bulk variant at all.
    "POST /intake/{session_id}/approve": ADMIN_WRITE,
    "POST /intake/{session_id}/attach-canonical": ADMIN_WRITE,
    "POST /intake/{session_id}/reject": ADMIN_WRITE,
    "POST /intake/{session_id}/request-changes": ADMIN_WRITE,
    "POST /kyc/bootstrap": SENSITIVE_WRITE,
    "PATCH /kyc/draft": STANDARD_WRITE,
    "POST /kyc/resubmit": SENSITIVE_WRITE,
    "POST /kyc/submit": SENSITIVE_WRITE,
    "POST /kyc/{kyc_record_id}/approve": ADMIN_WRITE,
    "POST /kyc/{kyc_record_id}/reject": ADMIN_WRITE,
    "POST /kyc/{kyc_record_id}/request-resubmit": ADMIN_WRITE,
    "POST /kyc/{kyc_record_id}/revoke": ADMIN_WRITE,
    "POST /kyc/{kyc_record_id}/start-review": ADMIN_WRITE,
    "POST /kyc/{kyc_record_id}/suspend": ADMIN_WRITE,
    "POST /listings/import": STANDARD_WRITE,
    "POST /listings/import/preview": STANDARD_WRITE,
    "POST /media/kyc-doc/sign": SENSITIVE_WRITE,
    "POST /vendor/supplier-invoices/sign": SENSITIVE_WRITE,
    "POST /vendor/supplier-invoices": SENSITIVE_WRITE,
    "POST /supplier-invoices/{invoice_id}/view": ADMIN_WRITE,
    "POST /media/sign": SENSITIVE_WRITE,
    "POST /merch/slots": ADMIN_WRITE,
    "POST /merch/slots/{slot_id}/draft": ADMIN_WRITE,
    "POST /merch/slots/{slot_id}/publish": ADMIN_WRITE,
    "POST /orders": PAYMENT_WRITE,
    "POST /orders/{order_id}/confirm-received": STANDARD_WRITE,
    "POST /orders/{order_id}/dispatch": PAYMENT_WRITE,
    "POST /orders/{order_id}/escrow": PAYMENT_WRITE,
    "POST /orders/{order_id}/evidence/sign": SENSITIVE_WRITE,
    "POST /orders/{order_id}/intervene": ADMIN_WRITE,
    "POST /orders/{order_id}/report-problem": SENSITIVE_WRITE,
    "POST /organiser/events": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/cancel": STANDARD_WRITE,
    "POST /organiser/advance/undertaking": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/end": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/publish": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/ticket-types": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/team": STANDARD_WRITE,
    "DELETE /organiser/events/{event_id}/team/{member_id}": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/promos": STANDARD_WRITE,
    "POST /organiser/events/{event_id}/affiliates": STANDARD_WRITE,
    "POST /payments/card/session": PAYMENT_WRITE,
    "POST /payments/card/{payment_id}/verify": PAYMENT_WRITE,
    "POST /payments/retry": PAYMENT_WRITE,
    "POST /payments/cancel-attempt": PAYMENT_WRITE,
    "POST /products/merge": ADMIN_WRITE,
    "PATCH /products/canonical/{product_id}": ADMIN_WRITE,
    "PATCH /products/canonical/{product_id}/status": ADMIN_WRITE,
    "PUT /products/{product_id}/relations": ADMIN_WRITE,
    # Vendor plans + canonical product photos (admin sub-routers, un-prefixed
    # keys). Enforced in-router (admin_vendor_plans._limit, keyed by admin id).
    # Multi-branch businesses (flag multi_branch). Enforced in-router: vendor
    # routes keyed by the owner (vendor_branches._limit), admin routes by the
    # acting admin (admin_branches._limit, un-prefixed admin keys).
    "PATCH /vendor/businesses/{business_id}": SENSITIVE_WRITE,
    "POST /vendor/businesses/{business_id}/branches": SENSITIVE_WRITE,
    "POST /vendor/businesses/{business_id}/evidence/sign": SENSITIVE_WRITE,
    "PUT /vendor/businesses/{business_id}/branches/{branch_id}/evidence": STANDARD_WRITE,
    "POST /vendor/businesses/{business_id}/branches/{branch_id}/submit": STANDARD_WRITE,
    "POST /vendor/businesses/{business_id}/staff": SENSITIVE_WRITE,
    "DELETE /vendor/businesses/{business_id}/staff/{staff_id}": STANDARD_WRITE,
    "POST /branches/{branch_id}/approve": ADMIN_WRITE,
    "POST /branches/{branch_id}/request-info": ADMIN_WRITE,
    "POST /branches/{branch_id}/reject": ADMIN_WRITE,
    "POST /branches/flags/{flag_id}/resolve": ADMIN_WRITE,
    "POST /branches/businesses/{business_id}/pacra": ADMIN_WRITE,
    # Paid extras + free trials (20261117020000). Enforced in-router: vendor routes
    # keyed by user (vendor_extras._limit), admin routes by the acting admin
    # (admin_extras._limit, un-prefixed admin keys).
    # Vendor sourcing hub (20261127100000). Vendor routes are registered by the router
    # itself; admin routes are enforced in-router (un-prefixed admin keys).
    "POST /import-requests/{request_id}/status": ADMIN_WRITE,
    "POST /import-requests/{request_id}/quotes": ADMIN_WRITE,
    "POST /made-in-zambia-claims/{listing_id}/decision": ADMIN_WRITE,
    "POST /vendor/extras/requests": STANDARD_WRITE,
    "POST /vendor/extras/requests/{request_id}/cancel": STANDARD_WRITE,
    "POST /vendor/extras/requests/{request_id}/accept": STANDARD_WRITE,
    "POST /extras": ADMIN_WRITE,
    "PATCH /extras/{extra_key}": ADMIN_WRITE,
    "POST /extras/requests/{request_id}/transition": ADMIN_WRITE,
    "POST /trials/{business_id}": ADMIN_WRITE,
    "POST /vendor-plans": ADMIN_WRITE,
    "PATCH /vendor-plans/{plan_key}": ADMIN_WRITE,
    "DELETE /vendor-plans/{plan_key}": ADMIN_WRITE,
    "PUT /vendors/{vendor_id}/plan": ADMIN_WRITE,
    "PUT /vendors/{vendor_id}/plan/override": ADMIN_WRITE,
    "DELETE /vendors/{vendor_id}/plan/override": ADMIN_WRITE,
    "POST /products/{product_id}/images": ADMIN_WRITE,
    "DELETE /products/{product_id}/images/{image_id}": ADMIN_WRITE,
    "POST /quotes/{quote_id}/decline": STANDARD_WRITE,
    "POST /quotes/{quote_id}/withdraw": STANDARD_WRITE,
    "POST /refunds/execute": PAYMENT_WRITE,
    "POST /returns": STANDARD_WRITE,
    "POST /returns/{return_id}/respond": STANDARD_WRITE,
    "POST /reviews": STANDARD_WRITE,
    "POST /reviews/{review_id}/reply": STANDARD_WRITE,
    "POST /service-reviews": STANDARD_WRITE,
    "POST /service-reviews/{review_id}/reply": STANDARD_WRITE,
    "POST /services/{service_id}/book": PAYMENT_WRITE,
    "POST /services/{service_id}/request-free": STANDARD_WRITE,
    "POST /me/free-bookings/{booking_id}/cancel": STANDARD_WRITE,
    "POST /vendor/free-bookings/{booking_id}/accept": STANDARD_WRITE,
    "POST /vendor/free-bookings/{booking_id}/decline": STANDARD_WRITE,
    "POST /support/send": ADMIN_WRITE,
    "POST /support/whatsapp-inbox/{message_id}/mark-handled": ADMIN_WRITE,
    "POST /tickets/checkout": PAYMENT_WRITE,
    "POST /tickets/rsvp": PAYMENT_WRITE,
    "POST /tickets/transfers/{transfer_id}/cancel": STANDARD_WRITE,
    "POST /tickets/transfers/{transfer_id}/claim": STANDARD_WRITE,
    "POST /tickets/verify": SENSITIVE_WRITE,
    "POST /tickets/verify/batch": SENSITIVE_WRITE,
    "POST /tickets/verify/override": SENSITIVE_WRITE,
    "POST /tickets/{ticket_id}/transfer": STANDARD_WRITE,
    "POST /telemetry/frontend-errors": TELEMETRY_FRONTEND_ERRORS,
    "POST /telemetry/views": TELEMETRY_VIEWS,
    # W8 offers (flag `bundles`). In-router enforcement uses the per-vendor
    # `vendor_offers_write` scope (30/min); admin pause/unpause is ADMIN_WRITE.
    "POST /vendor/offers": STANDARD_WRITE,
    "POST /vendor/offers/preview": STANDARD_WRITE,
    "PATCH /vendor/offers/{offer_id}": STANDARD_WRITE,
    "DELETE /vendor/offers/{offer_id}": STANDARD_WRITE,
    "POST /offers/{offer_id}/pause": ADMIN_WRITE,
    "POST /offers/{offer_id}/unpause": ADMIN_WRITE,
    "POST /vendor/collections": STANDARD_WRITE,
    "PATCH /vendor/collections/{collection_id}": STANDARD_WRITE,
    "DELETE /vendor/collections/{collection_id}": STANDARD_WRITE,
    "PUT /vendor/collections/{collection_id}/items": STANDARD_WRITE,
    "PUT /vendor/listings/{listing_id}/variants": STANDARD_WRITE,
    # M18-P05 intake review. Link mint/redeem are SENSITIVE: a link is a
    # single-use credential-adjacent artefact, so minting is deliberately cheap
    # to police and expensive to farm. Submission is SENSITIVE because it is the
    # one act that creates a listing from the WhatsApp lane.
    # M17-P02 clip upload. SENSITIVE: each call mints a signed slot for an 80 MB
    # direct upload, so the cost of farming it is Cloudinary credits, not CPU.
    "POST /clips": SENSITIVE_WRITE,
    # M17-P03 engagement. Likes/views/reports are idempotent by unique key, so a
    # flood costs one row at most — these ceilings bound request volume, not
    # correctness. Comments are the exception: free text is the only thing here a
    # spammer gains anything from repeating, so it gets the SENSITIVE ceiling.
    "DELETE /clips/{clip_id}/like": STANDARD_WRITE,
    "POST /clips/{clip_id}/comments": SENSITIVE_WRITE,
    "POST /clips/{clip_id}/like": STANDARD_WRITE,
    "POST /clips/{clip_id}/report": SENSITIVE_WRITE,
    "POST /clips/{clip_id}/view": STANDARD_WRITE,
    # M17-P06 vendor studio. Link management only — the upload itself is
    # "POST /clips" above.
    "DELETE /vendor/clips/{clip_id}/listings/{listing_id}": STANDARD_WRITE,
    "POST /vendor/clips/{clip_id}/listings": STANDARD_WRITE,
    # M17-P07 moderation, on the admin sub-router (keys are un-prefixed, matching
    # the existing /flags and /kyc entries).
    "POST /clips/reports/{report_id}/dismiss": ADMIN_WRITE,
    "POST /clips/reports/{report_id}/uphold": ADMIN_WRITE,
    "POST /clips/{clip_id}/approve": ADMIN_WRITE,
    "POST /clips/{clip_id}/reject": ADMIN_WRITE,
    "POST /clips/{clip_id}/takedown": ADMIN_WRITE,
    # M17-P08 cost guard reversal. ADMIN_WRITE like the rest of the admin plane;
    # the action is audited, so the ceiling here bounds volume, not accountability.
    "POST /clip-analytics/reset-kill-switch": ADMIN_WRITE,
    # Clips pilot allowlist edits (admin plane, audited per change).
    "POST /clip-pilot/vendors": ADMIN_WRITE,
    "DELETE /clip-pilot/vendors/{vendor_id}": ADMIN_WRITE,
    "POST /vendor/intake/links/redeem": SENSITIVE_WRITE,
    "POST /vendor/intake/sessions/{session_id}/link": SENSITIVE_WRITE,
    "POST /vendor/intake/sessions/{session_id}/submit": SENSITIVE_WRITE,
    "POST /vendor/listings": STANDARD_WRITE,
    # Service packages (docs/plan/service-packages.md).
    "POST /vendor/services/{service_id}/packages": STANDARD_WRITE,
    "PUT /vendor/services/{service_id}/packages/{package_id}": STANDARD_WRITE,
    "DELETE /vendor/services/{service_id}/packages/{package_id}": STANDARD_WRITE,
    "POST /vendor/services/{service_id}/packages/reorder": STANDARD_WRITE,
    "POST /vendor/services/{service_id}/packages/{package_id}/archive": STANDARD_WRITE,
    "PATCH /vendors/{vendor_id}/status": ADMIN_WRITE,
    "PUT /vendors/businesses/{business_id}/tpin": ADMIN_WRITE,
    "POST /vendor/listings/{listing_id}/images": STANDARD_WRITE,
    "POST /vendor/listings/{listing_id}/pause": STANDARD_WRITE,
    "POST /vendor/listings/{listing_id}/unpause": STANDARD_WRITE,
    "POST /vendor/orders/{order_id}/cod/confirm-collection": PAYMENT_WRITE,
    "POST /vendor/orders/{order_id}/cod/refuse-collection": PAYMENT_WRITE,
    "POST /vendor/orders/{order_id}/confirm": STANDARD_WRITE,
    "POST /vendor/orders/{order_id}/pack": STANDARD_WRITE,
    "POST /vendor/orders/{order_id}/ready-for-pickup": STANDARD_WRITE,
    "POST /vendor/orders/{order_id}/ready-for-collection": STANDARD_WRITE,
    "POST /vendor/orders/{order_id}/reject": STANDARD_WRITE,
    "POST /vendor/orders/{order_id}/ship": STANDARD_WRITE,
    "POST /vendor/payouts/method": PAYMENT_WRITE,
    "POST /vendor/devices": STANDARD_WRITE,
    "DELETE /vendor/devices/{device_id}": STANDARD_WRITE,
    "PUT /vendor/listings/{listing_id}/barcode": STANDARD_WRITE,
    "POST /vendor/pickup/verify": SENSITIVE_WRITE,
    "POST /vendor/services": STANDARD_WRITE,
    "PUT /admin/translations/overrides": ADMIN_WRITE,
    "PUT /organiser/ticket-types/{ticket_type_id}/allocations": STANDARD_WRITE,
    "PUT /organiser/ticket-types/{ticket_type_id}/early-bird": STANDARD_WRITE,
    "PUT /organiser/ticket-types/{ticket_type_id}/price-tiers": STANDARD_WRITE,
    # Coupons / gift orders / birthdays (flags coupons, gift_orders, birthday_greetings).
    # Coupon apply is SENSITIVE (code guessing) and also enforces its own
    # per-user + per-IP counters in routers/checkout_extras.py.
    "POST /checkout/steps/coupon": SENSITIVE_WRITE,
    "DELETE /checkout/steps/coupon": STANDARD_WRITE,
    "PUT /checkout/steps/gift": STANDARD_WRITE,
    "DELETE /checkout/steps/gift": STANDARD_WRITE,
    "POST /admin/coupons": ADMIN_WRITE,
    "PATCH /admin/coupons/{coupon_id}": ADMIN_WRITE,
    "POST /vendor/coupons": STANDARD_WRITE,
    "PATCH /vendor/coupons/{coupon_id}": STANDARD_WRITE,
    "PUT /account/birthday": SENSITIVE_WRITE,
    "DELETE /account/birthday": SENSITIVE_WRITE,
    "POST /internal/birthdays/tick": INTERNAL_CRON,
    "POST /internal/gifts/redact-tick": INTERNAL_CRON,
}


class UncoveredMutatingRoutesError(RuntimeError):
    """Raised at startup when a mutating route has no rate-limit policy."""


def route_id(method: str, path: str) -> str:
    """Stable registry key for a route: ``"{METHOD} {path}"``."""
    return f"{method.upper()} {path}"


def _iter_routes(routes: object) -> Iterator[Route]:
    """Recursively yield concrete :class:`Route` objects.

    FastAPI (>=0.139) wraps ``include_router`` results in an opaque
    ``_IncludedRouter`` exposing ``original_router``; we recurse through both
    that and any nested ``routes`` collection so no mounted route is missed.
    """
    if not isinstance(routes, (list, tuple)):
        return
    for route in routes:
        if isinstance(route, Route):
            yield route
        original = getattr(route, "original_router", None)
        if original is not None:
            yield from _iter_routes(getattr(original, "routes", None))
            continue
        nested = getattr(route, "routes", None)
        if nested is not None:
            yield from _iter_routes(nested)


def iter_mutating_route_ids(app: object) -> set[str]:
    """Return the route id of every mutating (POST/PUT/PATCH/DELETE) route."""
    ids: set[str] = set()
    routes = getattr(app, "routes", None)
    for route in _iter_routes(routes):
        methods = route.methods or set()
        for method in methods & MUTATING_METHODS:
            ids.add(route_id(method, route.path))
    return ids


def policy_for(method: str, path: str) -> RateLimitPolicy | None:
    """Look up the declared policy for a route, or ``None`` if exempt/unknown.

    Intended for a shared enforcement dependency/middleware so enforcement can
    read the declarative registry instead of editing each router.
    """
    return POLICIES.get(route_id(method, path))


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return str(getattr(route, "path", "") or "")


def _guest_cart_key(request: Request) -> str | None:
    """Stable per-guest bucket id from the signed guest-cart cookie, if valid.

    Only a cookie that verifies against our signing key is used, so a client
    cannot mint arbitrary bucket ids by sending garbage cookies.
    """
    cookie = request.cookies.get(GUEST_CART_COOKIE)
    if not cookie:
        return None
    try:
        payload = jwt.decode(
            cookie,
            get_settings().supabase_service_role_key,
            algorithms=["HS256"],
        )
    except Exception:  # noqa: BLE001 — invalid/forged cookie falls back to IP.
        return None
    token = payload.get("gt") if isinstance(payload, dict) else None
    if payload.get("typ") != "cart_guest" or not isinstance(token, str) or not token:
        return None
    return "gc:" + hashlib.sha256(token.encode()).hexdigest()[:32]


async def _rate_limit_actor_key(request: Request) -> str:
    """Counter actor: user id, else verified guest-cart id, else trusted client IP.

    The IP comes from :func:`trusted_client_key` (rightmost ``X-Forwarded-For``
    hop by default), never the client-supplied leftmost hop.
    """
    authorization = request.headers.get("Authorization")
    if authorization and authorization.startswith("Bearer "):
        try:
            user = await get_current_user(request, get_settings())
            return user.id
        except Exception:  # noqa: BLE001 — invalid token falls back to guest/IP.
            pass
    guest = _guest_cart_key(request)
    if guest is not None:
        return guest
    return trusted_client_key(request)


#: At most one outage report per process in this window, so a limiter outage is
#: visible in error tracking without one event per request.
LIMITER_OUTAGE_REPORT_SECONDS = 300.0

_outage_lock = threading.Lock()
_outage_last_report: float | None = None
_outage_unreported = 0


def _report_limiter_outage(rid: str) -> None:
    """Log a fail-open limiter error, at most once per reporting window."""
    global _outage_last_report, _outage_unreported
    now = time.monotonic()
    with _outage_lock:
        _outage_unreported += 1
        last = _outage_last_report
        if last is not None and now - last < LIMITER_OUTAGE_REPORT_SECONDS:
            return
        count, _outage_unreported = _outage_unreported, 0
        _outage_last_report = now
    logger.error(
        "rate limiter unavailable, requests allowed without a limit "
        "(route=%s, failures_since_last_report=%d)",
        rid,
        count,
        exc_info=True,
    )


async def enforce_registered_policy(request: Request) -> None:
    """Enforce the :data:`POLICIES` entry for the matched mutating route.

    Mounted as ``APIRouter(dependencies=[Depends(enforce_registered_policy)])`` on
    routers that declare policies in the registry but do not bump inline. Limits
    are keyed per user id (when a bearer token verifies) else per IP. Fail-open when
    the limiter backend is unavailable so a DB outage does not block writes; the
    outage is reported through :func:`_report_limiter_outage`.
    """
    if request.method not in MUTATING_METHODS:
        return

    path_template = _route_template(request)
    if not path_template:
        return

    rid = route_id(request.method, path_template)
    if rid in EXEMPT_ROUTE_IDS:
        return

    policy = POLICIES.get(rid)
    if policy is None:
        logger.warning("Mutating route %s has no registered rate-limit policy", rid)
        return

    key = f"{rid}|{await _rate_limit_actor_key(request)}"
    try:
        allowed, retry_after = bump_rate_counter(
            scope=policy.scope,
            key=key,
            window=policy.window,
            limit=policy.limit,
        )
    except Exception:  # noqa: BLE001 — fail-open on limiter outage.
        _report_limiter_outage(rid)
        return

    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="auth.errors.rate_limited",
            message="Too many requests",
        )


def assert_all_mutating_routes_covered(app: object) -> None:
    """Fail loudly if any mutating route lacks a declared rate-limit policy.

    Called once at startup. Every POST/PUT/PATCH/DELETE route in the live route
    table must either appear in :data:`POLICIES` or be in the explicit
    :data:`EXEMPT_ROUTE_IDS` allowlist. Raises
    :class:`UncoveredMutatingRoutesError` listing every gap.
    """
    mutating = iter_mutating_route_ids(app)
    covered = set(POLICIES) | EXEMPT_ROUTE_IDS
    uncovered = sorted(mutating - covered)
    if uncovered:
        listed = "\n  - ".join(uncovered)
        raise UncoveredMutatingRoutesError(
            "Mutating routes without a rate-limit policy (add to POLICIES in "
            "app/core/ratelimit_policies.py, or to the documented "
            f"EXEMPT_ROUTE_IDS allowlist):\n  - {listed}"
        )
