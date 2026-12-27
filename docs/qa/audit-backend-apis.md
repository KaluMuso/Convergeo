# Backend APIs — QA audit (code review)

**Branch:** `cursor/qa-audit-backend-apis-9260` (from `master`)  
**Scope:** `services/api` routers + cross-check against `apps/customer`, `apps/vendor`, `apps/admin`, and `infra/n8n/*.json`  
**Method:** Static review only (local OpenAPI from `create_app()`, authz matrix in `tests/test_authz_matrix.py`, client source grep). No staging/prod calls, no real credentials.  
**Auditor:** Cursor cloud agent (Grok Build)  
**Date:** 2026-12-10 (Africa/Harare)

## Summary

| Severity    | Confirmed | Suspected | Total |
| ----------- | --------- | --------- | ----- |
| Critical    | 1         | 0         | 1     |
| High        | 1         | 0         | 1     |
| Medium      | 4         | 1         | 5     |
| Low         | 1         | 0         | 1     |
| Improvement | 4         | 0         | 4     |

Live application surface (OpenAPI): **659 paths**, **756 method+path operations** (GET/POST/PATCH/PUT/DELETE). Mutating routes are registry-checked at startup via `assert_all_mutating_routes_covered` in `services/api/app/main.py`.

---

## Findings

### F-01 — Critical — Shared `/admin` router mounted five times at startup

|                            |                                                                                                                                                                                                                                                     |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                                                                                                                                                                           |
| **Location**               | `services/api/app/main.py:37-45` (`discover_routers`), plus `services/api/app/routers/admin_events.py:13`, `admin_event_advance_debts.py`, `admin_event_sponsors.py`, `admin_governance_ops.py` (each exports `router` from `admin_base`)           |
| **Steps**                  | 1. `create_app()` with dummy Supabase env. 2. Walk routes with `app.core.ratelimit_policies._iter_routes`. 3. Count `GET /admin/health`.                                                                                                            |
| **Expected**               | Each logical router included once; one `GET /admin/health` entry.                                                                                                                                                                                   |
| **Actual**                 | The same `admin_base.router` object is discovered **5×** (`discover_routers` finds modules whose top-level name is `router` and points at the shared admin tree). **Five** distinct route objects for `GET /admin/health` (same endpoint function). |
| **Impact**                 | Bloated route table (~1.7k `Route` nodes vs ~756 operations), OpenAPI floods duplicate-operation warnings, authz enumeration skewed; future middleware ordering bugs risk duplicate side effects if matching ever changes.                          |
| **Suggested verification** | Pytest: assert `len([r for r in _iter_routes(app.routes) if r.path == "/admin/health"])` == 1. CI grep: modules must not re-export `router` from `admin_base` (use side-effect-only `admin_router.include_router` pattern like `admin_kyc.py`).     |

### F-02 — High — Authz matrix under-enumerates nested admin routes (~227 ops)

|                            |                                                                                                                                                                                                                                                                                                                                                                                                        |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Status**                 | Confirmed                                                                                                                                                                                                                                                                                                                                                                                              |
| **Location**               | `services/api/tests/test_authz_matrix.py:246-256` (`_iter_api_routes`)                                                                                                                                                                                                                                                                                                                                 |
| **Steps**                  | Build OpenAPI ops set; build `_build_matrix()` entries; diff.                                                                                                                                                                                                                                                                                                                                          |
| **Expected**               | Every operation in OpenAPI appears in the structural authz matrix (or is explicitly exempt).                                                                                                                                                                                                                                                                                                           |
| **Actual**                 | Matrix size **529** vs OpenAPI **756** ops; **227** operations (mostly `/admin/*` nested `include_router` children) appear in OpenAPI but not in `_build_matrix()`. Examples: `DELETE /admin/home-feed/sections/{section_id}`, `GET /admin/ads/placements`, `PATCH /admin/vendor-plans/{plan_key}`. `__UNREGISTERED__` trip-wire count is still 0 because shallow classification misses them entirely. |
| **Impact**                 | Regression trip-wire in `test_authz_matrix` does not structurally assert guard dependencies for a large admin subset; reliance shifts to router-level `Depends(require_admin_scope)` inheritance without CI proof per route.                                                                                                                                                                           |
| **Suggested verification** | Extend `_iter_api_routes` to recurse `_IncludedRouter` chains the way `ratelimit_policies._iter_routes` does; fail CI if OpenAPI ops ⊄ matrix.                                                                                                                                                                                                                                                         |

### F-03 — Medium — OpenAPI emits duplicate operation IDs for admin surface

|                            |                                                                                                                           |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed (symptom); root cause linked to F-01                                                                            |
| **Location**               | Observed when calling `app.openapi()` locally; warnings reference handlers under `app/routers/admin_*.py`                 |
| **Steps**                  | `create_app().openapi()` and capture stderr.                                                                              |
| **Expected**               | Unique operationId per handler.                                                                                           |
| **Actual**                 | Hundreds of `UserWarning: Duplicate Operation ID ...` (e.g. `admin_health_admin_health_get`, product image admin routes). |
| **Impact**                 | Broken/confusing generated clients and docs; masks real duplicates in review.                                             |
| **Suggested verification** | After F-01 fix, regenerate OpenAPI and assert zero duplicate operationId warnings.                                        |

### F-04 — Medium — Shared `createApiClient` has no timeout or retry

|                            |                                                                                                                                 |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                                                       |
| **Location**               | `packages/config/src/api-client.ts:94-102`                                                                                      |
| **Steps**                  | Read `request()` implementation used by all three apps.                                                                         |
| **Expected**               | Bounded wait on slow 3G / hung API; optional safe retry for idempotent GETs.                                                    |
| **Actual**                 | Bare `fetch()` with no `AbortSignal`/timeout; network errors become `ApiError("network_error")` only; no retry.                 |
| **Impact**                 | Checkout, cart, and admin boards can hang indefinitely; poor UX on Zambia mobile networks.                                      |
| **Suggested verification** | Unit test with mocked `fetch` never resolving → assert abort/timeout within budget; manual Fast-3G checkout with API blackhole. |

### F-05 — Medium — `engagement-api` swallows API failures (silent data drift)

|                            |                                                                                                                           |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                                                 |
| **Location**               | `apps/customer/lib/engagement-api.ts:20-41` (`apiRequest` returns `null` on any non-OK or JSON failure)                   |
| **Steps**                  | Trace wishlist / listing-alerts sync on login.                                                                            |
| **Expected**               | Non-blocking sync (documented) but observable failure (telemetry/log) and no silent merge on partial failure.             |
| **Actual**                 | Any HTTP error or parse error returns `null`; callers treat as empty server state. No timeout (same bare `fetch`).        |
| **Impact**                 | User believes wishlist synced; local storage diverges without signal.                                                     |
| **Suggested verification** | Vitest: mock 500 on `GET /account/wishlist` → assert Sentry/console hook or user-visible soft warning (product decision). |

### F-06 — Medium — Inconsistent HTTP clients across apps (error-handling gap)

|                            |                                                                                                                                                                                                            |
| -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                                                                                                                                  |
| **Location**               | `packages/config/src/api-client.ts` vs `apps/customer/lib/engagement-api.ts`, `apps/customer/lib/social/contacts-api.ts`, `apps/customer/lib/listing-view-telemetry.ts` (direct `fetch` + ad hoc handling) |
| **Steps**                  | Grep `getApiBaseUrl()` + `fetch(` under `apps/*/lib`.                                                                                                                                                      |
| **Expected**               | One client path with uniform `ApiError`, request_id surfacing, and timeout policy.                                                                                                                         |
| **Actual**                 | Many feature modules bypass `createApiClient` (no shared envelope parsing, no auth header helper on some paths).                                                                                           |
| **Impact**                 | Harder to audit callers; inconsistent failure UX; duplicate base-URL join logic.                                                                                                                           |
| **Suggested verification** | ESLint rule or codemod guard: API calls must go through `@vergeo/config` client unless allowlisted (telemetry beacon).                                                                                     |

### F-07 — Medium (suspected) — Authz matrix route walk diverges from rate-limit walk

|                            |                                                                                                                                       |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Suspected                                                                                                                             |
| **Location**               | `tests/test_authz_matrix.py:_iter_api_routes` vs `app/core/ratelimit_policies.py:_iter_routes`                                        |
| **Steps**                  | Compare implementations side by side.                                                                                                 |
| **Expected**               | Single shared iterator for security tooling.                                                                                          |
| **Actual**                 | Rate-limit startup uses recursive `_iter_routes` (handles `_IncludedRouter`); authz matrix uses shallower walk. Counts differ (F-02). |
| **Impact**                 | Future drift: a route covered for rate limits may be absent from authz tests.                                                         |
| **Suggested verification** | Refactor to one `iter_api_routes(app)` used by both modules; single test locks parity.                                                |

### F-08 — Low — Lenco/WhatsApp webhooks intentionally exempt from rate-limit registry

|                            |                                                                                                                                 |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed (by design)                                                                                                           |
| **Location**               | `services/api/app/core/ratelimit_policies.py:131-136` (`EXEMPT_ROUTE_IDS`)                                                      |
| **Steps**                  | Inspect exempt set and webhook routers.                                                                                         |
| **Expected**               | Documented exemption for provider retries.                                                                                      |
| **Actual**                 | `POST /webhooks/lenco` and `POST /webhooks/whatsapp` exempt; other webhooks (`waha-intake`, Cloudinary) have explicit policies. |
| **Impact**                 | None if WAF/ingress throttles; otherwise unbounded provider replay volume hits app layer.                                       |
| **Suggested verification** | Document in ops runbook; optional edge rate limit on `/webhooks/*` in Caddy/Cloudflare.                                         |

### F-09 — Improvement — n8n workflow URLs align with API internal routes

|                            |                                                                                                       |
| -------------------------- | ----------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                             |
| **Location**               | `infra/n8n/*.json` (`{{$env.API_URL}}/internal/...`) vs OpenAPI `paths`                               |
| **Steps**                  | Extract all `API_URL` suffix paths from 45 workflow JSON files; compare to OpenAPI.                   |
| **Expected**               | Every n8n POST/GET maps to a live internal route with `X-Internal-Token` auth class.                  |
| **Actual**                 | **0 mismatches** across abandoned-cart, payouts, reconciliation, tickets, digest, embeddings, etc.    |
| **Suggested verification** | CI script: parse `infra/n8n` URLs and assert membership in OpenAPI paths (method POST unless stated). |

### F-10 — Improvement — Lenco payment webhook persistence is idempotent

|                            |                                                                                                                |
| -------------------------- | -------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                                      |
| **Location**               | `services/api/app/routers/webhooks_lenco.py:32-48` (`_persist_webhook_event`, unique violation → return False) |
| **Steps**                  | Code review of insert + `23505` handling.                                                                      |
| **Expected**               | Duplicate provider event IDs do not double-process.                                                            |
| **Actual**                 | Insert into `webhook_events`; duplicates logged and ignored; handler returns `accepted`.                       |
| **Suggested verification** | `uv run pytest services/api/tests` targeting Lenco webhook tests (duplicate delivery scenario).                |

### F-11 — Improvement — WhatsApp delivery status webhook updates are idempotent

|                            |                                                                                  |
| -------------------------- | -------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                        |
| **Location**               | `services/api/app/routers/webhooks_whatsapp.py:159-185` (`_apply_status_update`) |
| **Steps**                  | Review rank-based delivery_status merge and early return when unchanged.         |
| **Expected**               | Retried Meta callbacks do not regress status.                                    |
| **Actual**                 | No-op when status and delivery rank unchanged.                                   |
| **Suggested verification** | Unit test double-apply same callback → single DB update.                         |

### F-12 — Improvement — WAHA intake replay dedupe uses webhook_events claim

|                            |                                                                       |
| -------------------------- | --------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                             |
| **Location**               | `services/api/app/routers/webhooks_waha_intake.py:131-141`, `250-252` |
| **Steps**                  | Review `_claim_event` insert + gate 10.                               |
| **Expected**               | Replayed `event_id` does not create duplicate intake sessions.        |
| **Actual**                 | Insert failure returns False → 200 with no further processing.        |
| **Suggested verification** | Intake test: post same synthetic event twice → one session row.       |

### F-13 — Improvement — Customer mini-cart coalesces concurrent `GET /cart`

|                            |                                                                                                                 |
| -------------------------- | --------------------------------------------------------------------------------------------------------------- |
| **Status**                 | Confirmed                                                                                                       |
| **Location**               | `apps/customer/app/[locale]/(shop)/_components/cart/mini-cart-drawer.tsx:640-664` (`refreshCart` in-flight key) |
| **Steps**                  | Read comment + `inFlightRefresh` logic; see `mini-cart-idempotency.test.ts`.                                    |
| **Expected**               | Avoid redundant cart GET storms on navigation.                                                                  |
| **Actual**                 | Shared promise keyed by scope/session/mutation version; tests assert single GET.                                |
| **Suggested verification** | Existing vitest `mini-cart-idempotency.test.ts` in CI.                                                          |

---

## Endpoint inventory (Appendix A)

Columns: **Method**, **Path**, **OpenAPI tags** (proxy for router module), **Rate-limit scope** (`—` = read or enforced elsewhere). Auth dependency, request/response models, and UI callers are derived from router `Depends(...)` / `response_model=` and grep of `createApiClient` / `*-client.ts` / `*-api.ts` under `apps/` (see caller notes below table).

**Caller map (representative, not exhaustive):**

| Surface  | Primary wrappers                                                                  | Example routes                                                                          |
| -------- | --------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| Customer | `apps/customer/lib/*-api.ts`, `createApiClient` in routes, `mini-cart-drawer.tsx` | `/cart`, `/checkout/steps/*`, `/directory/{slug}`, `/payments/*`, `/account/*`, `/me/*` |
| Vendor   | `apps/vendor/**/_lib/*-client.ts`                                                 | `/vendor/*`, `/rfq`, `/returns/*`, organiser `/organiser/*`                             |
| Admin    | `apps/admin/**/_components/api.ts`, `*-api.ts`                                    | `/admin/*`, dispute actions `/disputes/{id}/escalate`                                   |
| n8n jobs | `infra/n8n/*.json`                                                                | `/internal/*` (+ `X-Internal-Token`)                                                    |

| Method | Path                                                                | Tags                             | Rate limit                   |
| ------ | ------------------------------------------------------------------- | -------------------------------- | ---------------------------- |
| GET    | `/account/addresses`                                                | account                          | —                            |
| POST   | `/account/addresses`                                                | account                          | write_standard               |
| DELETE | `/account/addresses/{address_id}`                                   | account                          | write_standard               |
| GET    | `/account/addresses/{address_id}`                                   | account                          | —                            |
| PATCH  | `/account/addresses/{address_id}`                                   | account                          | write_standard               |
| DELETE | `/account/birthday`                                                 | account                          | write_sensitive              |
| GET    | `/account/birthday`                                                 | account                          | —                            |
| PUT    | `/account/birthday`                                                 | account                          | write_sensitive              |
| GET    | `/account/consents/delivery-partner`                                | privacy-consents                 | —                            |
| PUT    | `/account/consents/delivery-partner`                                | privacy-consents                 | write_standard               |
| POST   | `/account/delete`                                                   | privacy                          | write_sensitive              |
| POST   | `/account/event-team/accept`                                        | event-team                       | write_sensitive              |
| POST   | `/account/export`                                                   | privacy                          | write_sensitive              |
| PATCH  | `/account/onboarding`                                               | account                          | write_standard               |
| GET    | `/account/orders`                                                   | customer-orders                  | —                            |
| GET    | `/account/orders/{order_id}`                                        | customer-orders                  | —                            |
| GET    | `/account/orders/{order_id}/delivery`                               | order-delivery                   | —                            |
| GET    | `/account/orders/{order_id}/door-payment`                           | order-delivery                   | —                            |
| POST   | `/account/orders/{order_id}/door-payment`                           | order-delivery                   | write_payment                |
| POST   | `/account/orders/{order_id}/door-payment/poll`                      | order-delivery                   | write_payment                |
| GET    | `/account/orders/{order_id}/gift-receipt`                           | customer-orders                  | —                            |
| GET    | `/account/orders/{order_id}/pickup-qr`                              | customer-orders                  | —                            |
| GET    | `/account/preferences`                                              | account                          | —                            |
| PATCH  | `/account/preferences`                                              | account                          | write_standard               |
| GET    | `/account/profile`                                                  | account                          | —                            |
| PATCH  | `/account/profile`                                                  | account                          | write_standard               |
| GET    | `/account/recently-viewed`                                          | account                          | —                            |
| POST   | `/account/recently-viewed`                                          | account                          | write_standard               |
| GET    | `/account/tickets`                                                  | ticket-wallet                    | —                            |
| GET    | `/account/tickets/{ticket_id}`                                      | ticket-wallet                    | —                            |
| POST   | `/account/tickets/{ticket_id}/cancel`                               | ticket-wallet                    | write_payment                |
| GET    | `/account/tickets/{ticket_id}/cancel-policy`                        | ticket-wallet                    | —                            |
| GET    | `/account/tickets/{ticket_id}/horizon`                              | ticket-wallet                    | —                            |
| POST   | `/account/tickets/{ticket_id}/reschedule-opt-out`                   | ticket-wallet                    | write_payment                |
| GET    | `/account/wishlist`                                                 | account                          | —                            |
| PUT    | `/account/wishlist`                                                 | account                          | write_standard               |
| GET    | `/admin/accounts`                                                   | admin-accounts                   | —                            |
| GET    | `/admin/accounts/lookup`                                            | admin-accounts                   | —                            |
| POST   | `/admin/accounts/{user_id}/deactivate`                              | admin-accounts                   | write_sensitive              |
| GET    | `/admin/ads/placements`                                             | admin,admin-home-feed            | —                            |
| POST   | `/admin/ads/placements`                                             | admin,admin-home-feed            | —                            |
| PATCH  | `/admin/ads/placements/{placement_id}`                              | admin,admin-home-feed            | —                            |
| POST   | `/admin/ads/placements/{placement_id}/transition`                   | admin,admin-home-feed            | —                            |
| GET    | `/admin/ads/targets`                                                | admin,admin-home-feed            | —                            |
| POST   | `/admin/ai-assist/reset-text-kill`                                  | admin,admin-ai-assist            | —                            |
| POST   | `/admin/ai-assist/suggest`                                          | admin,admin-ai-assist            | —                            |
| POST   | `/admin/ai-assist/suggestions/{suggestion_id}/decision`             | admin,admin-ai-assist            | —                            |
| POST   | `/admin/ai-spend/reset-kill-switch`                                 | admin                            | write_admin                  |
| GET    | `/admin/analytics/export`                                           | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/analytics/growth`                                           | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/analytics/insights`                                         | admin,admin-analytics            | —                            |
| GET    | `/admin/analytics/overview`                                         | admin,admin-analytics            | —                            |
| GET    | `/admin/analytics/performance`                                      | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/analytics/products-funnel`                                  | admin,admin-analytics            | —                            |
| GET    | `/admin/analytics/revenue`                                          | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/analytics/search-demand`                                    | admin,admin-analytics            | —                            |
| GET    | `/admin/analytics/services-events`                                  | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/analytics/status`                                           | admin,admin-analytics            | —                            |
| GET    | `/admin/analytics/users`                                            | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/analytics/vendors`                                          | admin,admin-analytics-dashboards | —                            |
| GET    | `/admin/ask-audit`                                                  | admin,admin-ask-audit            | —                            |
| GET    | `/admin/audit-log`                                                  | admin-audit-log                  | —                            |
| GET    | `/admin/branches`                                                   | admin,admin-branches             | —                            |
| POST   | `/admin/branches/businesses/{business_id}/pacra`                    | admin,admin-branches             | —                            |
| GET    | `/admin/branches/flags`                                             | admin,admin-branches             | —                            |
| POST   | `/admin/branches/flags/{flag_id}/resolve`                           | admin,admin-branches             | —                            |
| GET    | `/admin/branches/{branch_id}`                                       | admin,admin-branches             | —                            |
| POST   | `/admin/branches/{branch_id}/approve`                               | admin,admin-branches             | —                            |
| POST   | `/admin/branches/{branch_id}/reject`                                | admin,admin-branches             | —                            |
| POST   | `/admin/branches/{branch_id}/request-info`                          | admin,admin-branches             | —                            |
| GET    | `/admin/business`                                                   | admin-business                   | —                            |
| POST   | `/admin/business/{buyer_id}/reject`                                 | admin-business                   | write_admin                  |
| POST   | `/admin/business/{buyer_id}/verify`                                 | admin-business                   | write_admin                  |
| GET    | `/admin/catalog/events`                                             | admin,admin-catalog-control      | —                            |
| PATCH  | `/admin/catalog/events/{entity_id}`                                 | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/events/{entity_id}/moderate`                        | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/events/{entity_id}/restore`                         | admin,admin-catalog-control      | —                            |
| GET    | `/admin/catalog/listings`                                           | admin,admin-catalog-control      | —                            |
| PATCH  | `/admin/catalog/listings/{entity_id}`                               | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/listings/{entity_id}/moderate`                      | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/listings/{entity_id}/restore`                       | admin,admin-catalog-control      | —                            |
| GET    | `/admin/catalog/services`                                           | admin,admin-catalog-control      | —                            |
| PATCH  | `/admin/catalog/services/{entity_id}`                               | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/services/{entity_id}/moderate`                      | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/services/{entity_id}/restore`                       | admin,admin-catalog-control      | —                            |
| GET    | `/admin/catalog/taxonomy`                                           | admin,admin-taxonomy             | —                            |
| POST   | `/admin/catalog/taxonomy`                                           | admin,admin-taxonomy             | —                            |
| POST   | `/admin/catalog/taxonomy/image/sign`                                | admin,admin-taxonomy             | —                            |
| POST   | `/admin/catalog/taxonomy/{umbrella}/reorder`                        | admin,admin-taxonomy             | —                            |
| DELETE | `/admin/catalog/taxonomy/{umbrella}/{node_id}`                      | admin,admin-taxonomy             | —                            |
| PATCH  | `/admin/catalog/taxonomy/{umbrella}/{node_id}`                      | admin,admin-taxonomy             | —                            |
| POST   | `/admin/catalog/taxonomy/{umbrella}/{node_id}/move`                 | admin,admin-taxonomy             | —                            |
| POST   | `/admin/catalog/taxonomy/{umbrella}/{node_id}/status`               | admin,admin-taxonomy             | —                            |
| GET    | `/admin/catalog/vendors`                                            | admin,admin-catalog-control      | —                            |
| PATCH  | `/admin/catalog/vendors/{entity_id}`                                | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/vendors/{entity_id}/moderate`                       | admin,admin-catalog-control      | —                            |
| POST   | `/admin/catalog/vendors/{entity_id}/restore`                        | admin,admin-catalog-control      | —                            |
| GET    | `/admin/clip-analytics`                                             | admin,admin-clips                | —                            |
| POST   | `/admin/clip-analytics/reset-kill-switch`                           | admin,admin-clips                | —                            |
| GET    | `/admin/clip-pilot`                                                 | admin,admin-clips                | —                            |
| POST   | `/admin/clip-pilot/vendors`                                         | admin,admin-clips                | —                            |
| DELETE | `/admin/clip-pilot/vendors/{vendor_id}`                             | admin,admin-clips                | —                            |
| GET    | `/admin/clips`                                                      | admin,admin-clips                | —                            |
| GET    | `/admin/clips/reports`                                              | admin,admin-clips                | —                            |
| POST   | `/admin/clips/reports/{report_id}/dismiss`                          | admin,admin-clips                | —                            |
| POST   | `/admin/clips/reports/{report_id}/uphold`                           | admin,admin-clips                | —                            |
| GET    | `/admin/clips/{clip_id}`                                            | admin,admin-clips                | —                            |
| POST   | `/admin/clips/{clip_id}/approve`                                    | admin,admin-clips                | —                            |
| POST   | `/admin/clips/{clip_id}/reject`                                     | admin,admin-clips                | —                            |
| POST   | `/admin/clips/{clip_id}/takedown`                                   | admin,admin-clips                | —                            |
| GET    | `/admin/config/busy-mode`                                           | admin,admin-config               | —                            |
| PUT    | `/admin/config/busy-mode`                                           | admin,admin-config               | —                            |
| GET    | `/admin/config/categories`                                          | admin,admin-config               | —                            |
| GET    | `/admin/config/categories/ai/cost-log`                              | admin,admin-config               | —                            |
| GET    | `/admin/config/categories/ai/status`                                | admin,admin-config               | —                            |
| POST   | `/admin/config/categories/ai/{category_id}/adopt-image`             | admin,admin-config               | —                            |
| POST   | `/admin/config/categories/ai/{category_id}/generate-images`         | admin,admin-config               | —                            |
| POST   | `/admin/config/categories/ai/{category_id}/suggest-copy`            | admin,admin-config               | —                            |
| POST   | `/admin/config/categories/ai/{category_id}/translate-copy`          | admin,admin-config               | —                            |
| GET    | `/admin/config/categories/presentations`                            | admin,admin-config               | —                            |
| POST   | `/admin/config/categories/reorder`                                  | admin,admin-config               | —                            |
| PATCH  | `/admin/config/categories/{category_id}`                            | admin,admin-config               | —                            |
| DELETE | `/admin/config/categories/{category_id}/presentation`               | admin,admin-config               | —                            |
| PUT    | `/admin/config/categories/{category_id}/presentation`               | admin,admin-config               | —                            |
| POST   | `/admin/config/category-media/sign`                                 | admin,admin-config               | —                            |
| GET    | `/admin/config/commissions`                                         | admin,admin-config               | —                            |
| PATCH  | `/admin/config/commissions/{category_key}`                          | admin,admin-config               | —                            |
| GET    | `/admin/config/delivery-zones`                                      | admin,admin-config               | —                            |
| PATCH  | `/admin/config/delivery-zones/{zone_key}`                           | admin,admin-config               | —                            |
| GET    | `/admin/config/flags`                                               | admin,admin-config               | —                            |
| PATCH  | `/admin/config/flags/{flag}`                                        | admin,admin-config               | —                            |
| GET    | `/admin/config/platform`                                            | admin,admin-config               | —                            |
| PATCH  | `/admin/config/platform/{key}`                                      | admin,admin-config               | —                            |
| GET    | `/admin/config/taxonomy/{umbrella}/presentations`                   | admin,admin-config               | —                            |
| DELETE | `/admin/config/taxonomy/{umbrella}/{category_slug}/presentation`    | admin,admin-config               | —                            |
| PUT    | `/admin/config/taxonomy/{umbrella}/{category_slug}/presentation`    | admin,admin-config               | —                            |
| GET    | `/admin/coupons`                                                    | admin-coupons                    | —                            |
| POST   | `/admin/coupons`                                                    | admin-coupons                    | write_admin                  |
| PATCH  | `/admin/coupons/{coupon_id}`                                        | admin-coupons                    | write_admin                  |
| GET    | `/admin/dashboard`                                                  | admin,admin-dashboard            | —                            |
| GET    | `/admin/dispatch/board`                                             | admin,admin-dispatch             | —                            |
| GET    | `/admin/dispatch/couriers`                                          | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/couriers`                                          | admin,admin-dispatch             | —                            |
| PATCH  | `/admin/dispatch/couriers/{courier_id}`                             | admin,admin-dispatch             | —                            |
| GET    | `/admin/dispatch/door-payment/exceptions`                           | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/door-payment/exceptions/{exception_id}/resolve`    | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests`                                          | admin,admin-dispatch             | —                            |
| GET    | `/admin/dispatch/requests/{dispatch_id}`                            | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/complete`                   | admin,admin-dispatch             | —                            |
| PATCH  | `/admin/dispatch/requests/{dispatch_id}/cost`                       | admin,admin-dispatch             | —                            |
| GET    | `/admin/dispatch/requests/{dispatch_id}/door-payment`               | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/door-payment/arrived`       | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/door-payment/cash`          | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/door-payment/poll`          | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/door-payment/request`       | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/handover`                   | admin,admin-dispatch             | —                            |
| GET    | `/admin/dispatch/requests/{dispatch_id}/message`                    | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/notify`                     | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/returned`                   | admin,admin-dispatch             | —                            |
| POST   | `/admin/dispatch/requests/{dispatch_id}/transition`                 | admin,admin-dispatch             | —                            |
| GET    | `/admin/disputes`                                                   | admin,admin-disputes             | —                            |
| GET    | `/admin/disputes/{dispute_id}`                                      | admin,admin-disputes             | —                            |
| POST   | `/admin/disputes/{dispute_id}/decide`                               | admin,admin-disputes             | —                            |
| GET    | `/admin/disputes/{dispute_id}/notes`                                | admin                            | —                            |
| POST   | `/admin/disputes/{dispute_id}/notes`                                | admin                            | write_admin                  |
| POST   | `/admin/echo`                                                       | admin                            | write_admin                  |
| GET    | `/admin/event-advance-debts`                                        | admin                            | —                            |
| POST   | `/admin/event-advance-debts/repayments`                             | admin                            | write_payment                |
| GET    | `/admin/event-sponsors`                                             | admin                            | —                            |
| POST   | `/admin/event-sponsors/{event_id}/review`                           | admin                            | write_admin                  |
| GET    | `/admin/events`                                                     | admin                            | —                            |
| GET    | `/admin/events/high-value-queue`                                    | admin                            | —                            |
| GET    | `/admin/events/organisers`                                          | admin                            | —                            |
| POST   | `/admin/events/{event_id}/cancel`                                   | admin                            | write_sensitive              |
| POST   | `/admin/events/{event_id}/high-value-verify`                        | admin                            | write_admin                  |
| POST   | `/admin/events/{event_id}/unpublish`                                | admin                            | write_admin                  |
| GET    | `/admin/extras`                                                     | admin,admin-extras               | —                            |
| POST   | `/admin/extras`                                                     | admin,admin-extras               | —                            |
| GET    | `/admin/extras/requests`                                            | admin,admin-extras               | —                            |
| POST   | `/admin/extras/requests/{request_id}/transition`                    | admin,admin-extras               | —                            |
| PATCH  | `/admin/extras/{extra_key}`                                         | admin,admin-extras               | —                            |
| GET    | `/admin/flags`                                                      | admin,admin-flags                | —                            |
| POST   | `/admin/flags/{flag_id}/dismiss`                                    | admin,admin-flags                | —                            |
| POST   | `/admin/flags/{flag_id}/escalate-suspend`                           | admin,admin-flags                | —                            |
| POST   | `/admin/flags/{flag_id}/remove`                                     | admin,admin-flags                | —                            |
| POST   | `/admin/flags/{flag_id}/unpublish`                                  | admin,admin-flags                | —                            |
| POST   | `/admin/flags/{flag_id}/warn-vendor`                                | admin,admin-flags                | —                            |
| GET    | `/admin/flash-deals`                                                | admin,admin-retention            | —                            |
| POST   | `/admin/flash-deals`                                                | admin,admin-retention            | —                            |
| PATCH  | `/admin/flash-deals/{deal_id}`                                      | admin,admin-retention            | —                            |
| GET    | `/admin/governance/vendors`                                         | admin,admin-governance           | —                            |
| GET    | `/admin/health`                                                     | admin                            | —                            |
| GET    | `/admin/home-feed/preview`                                          | admin,admin-home-feed            | —                            |
| GET    | `/admin/home-feed/sections`                                         | admin,admin-home-feed            | —                            |
| POST   | `/admin/home-feed/sections`                                         | admin,admin-home-feed            | —                            |
| POST   | `/admin/home-feed/sections/reorder`                                 | admin,admin-home-feed            | —                            |
| DELETE | `/admin/home-feed/sections/{section_id}`                            | admin,admin-home-feed            | —                            |
| PATCH  | `/admin/home-feed/sections/{section_id}`                            | admin,admin-home-feed            | —                            |
| GET    | `/admin/import-requests`                                            | admin,admin-import-requests      | —                            |
| POST   | `/admin/import-requests/{request_id}/quotes`                        | admin,admin-import-requests      | —                            |
| POST   | `/admin/import-requests/{request_id}/status`                        | admin,admin-import-requests      | —                            |
| GET    | `/admin/intake`                                                     | admin,admin-intake               | —                            |
| GET    | `/admin/intake/{session_id}`                                        | admin,admin-intake               | —                            |
| POST   | `/admin/intake/{session_id}/approve`                                | admin,admin-intake               | —                            |
| POST   | `/admin/intake/{session_id}/attach-canonical`                       | admin,admin-intake               | —                            |
| POST   | `/admin/intake/{session_id}/reject`                                 | admin,admin-intake               | —                            |
| POST   | `/admin/intake/{session_id}/request-changes`                        | admin,admin-intake               | —                            |
| GET    | `/admin/inventory`                                                  | admin-catalog-oversight          | —                            |
| GET    | `/admin/kyc`                                                        | admin,admin-kyc                  | —                            |
| GET    | `/admin/kyc/orphaned-tiers`                                         | admin,admin-kyc                  | —                            |
| GET    | `/admin/kyc/{kyc_record_id}`                                        | admin,admin-kyc                  | —                            |
| POST   | `/admin/kyc/{kyc_record_id}/approve`                                | admin,admin-kyc                  | —                            |
| POST   | `/admin/kyc/{kyc_record_id}/reject`                                 | admin,admin-kyc                  | —                            |
| POST   | `/admin/kyc/{kyc_record_id}/request-resubmit`                       | admin,admin-kyc                  | —                            |
| POST   | `/admin/kyc/{kyc_record_id}/revoke`                                 | admin,admin-kyc                  | —                            |
| POST   | `/admin/kyc/{kyc_record_id}/start-review`                           | admin,admin-kyc                  | —                            |
| POST   | `/admin/kyc/{kyc_record_id}/suspend`                                | admin,admin-kyc                  | —                            |
| GET    | `/admin/licences`                                                   | admin,admin-licences             | —                            |
| GET    | `/admin/licences/expiring`                                          | admin,admin-licences             | —                            |
| POST   | `/admin/licences/{licence_id}/reject`                               | admin,admin-licences             | —                            |
| POST   | `/admin/licences/{licence_id}/revoke`                               | admin,admin-licences             | —                            |
| POST   | `/admin/licences/{licence_id}/verify`                               | admin,admin-licences             | —                            |
| GET    | `/admin/logistics/area-distances`                                   | admin,admin-logistics            | —                            |
| PATCH  | `/admin/logistics/area-distances/{from_area}/{to_area}`             | admin,admin-logistics            | —                            |
| PATCH  | `/admin/logistics/area-pricing`                                     | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/area-pricing/settings`                            | admin,admin-logistics            | —                            |
| PUT    | `/admin/logistics/area-pricing/settings`                            | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/areas`                                            | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/cash/cash-up`                                     | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/cash/custody`                                     | admin,admin-logistics            | —                            |
| POST   | `/admin/logistics/cash/remittances`                                 | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/intercity-rates`                                  | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/margin-report`                                    | admin,admin-logistics            | —                            |
| GET    | `/admin/logistics/pricing-switches`                                 | admin,admin-logistics            | —                            |
| PATCH  | `/admin/logistics/rain-mode`                                        | admin,admin-logistics            | —                            |
| GET    | `/admin/made-in-zambia-claims`                                      | admin,admin-made-in-zambia       | —                            |
| POST   | `/admin/made-in-zambia-claims/{listing_id}/decision`                | admin,admin-made-in-zambia       | —                            |
| GET    | `/admin/me/permissions`                                             | admin-roles                      | —                            |
| GET    | `/admin/merch/hero-variants`                                        | admin,admin-merch                | —                            |
| GET    | `/admin/merch/preview-url`                                          | admin,admin-merch                | —                            |
| GET    | `/admin/merch/slots`                                                | admin,admin-merch                | —                            |
| POST   | `/admin/merch/slots`                                                | admin,admin-merch                | —                            |
| DELETE | `/admin/merch/slots/{slot_id}`                                      | admin,admin-merch                | —                            |
| PATCH  | `/admin/merch/slots/{slot_id}`                                      | admin,admin-merch                | —                            |
| POST   | `/admin/merch/slots/{slot_id}/draft`                                | admin,admin-merch                | —                            |
| POST   | `/admin/merch/slots/{slot_id}/publish`                              | admin,admin-merch                | —                            |
| GET    | `/admin/offers`                                                     | admin,admin-offers               | —                            |
| POST   | `/admin/offers/{offer_id}/pause`                                    | admin,admin-offers               | —                            |
| POST   | `/admin/offers/{offer_id}/unpause`                                  | admin,admin-offers               | —                            |
| GET    | `/admin/orders/search`                                              | admin,admin-orders               | —                            |
| GET    | `/admin/orders/{order_id}`                                          | admin,admin-orders               | —                            |
| POST   | `/admin/orders/{order_id}/cod/confirm-collection`                   | cod,admin-cod                    | write_payment                |
| POST   | `/admin/orders/{order_id}/cod/refuse-collection`                    | cod,admin-cod                    | write_payment                |
| POST   | `/admin/orders/{order_id}/dispatch`                                 | admin,admin-orders               | —                            |
| POST   | `/admin/orders/{order_id}/escrow`                                   | admin,admin-orders               | —                            |
| POST   | `/admin/orders/{order_id}/intervene`                                | admin,admin-orders               | —                            |
| GET    | `/admin/products/canonical`                                         | admin,admin-canonical-products   | —                            |
| PATCH  | `/admin/products/canonical/{product_id}`                            | admin,admin-canonical-products   | —                            |
| PATCH  | `/admin/products/canonical/{product_id}/status`                     | admin,admin-canonical-products   | —                            |
| GET    | `/admin/products/duplicates`                                        | admin,admin-products             | —                            |
| POST   | `/admin/products/merge`                                             | admin,admin-products             | —                            |
| GET    | `/admin/products/search`                                            | admin,admin-products             | —                            |
| GET    | `/admin/products/{product_id}/images`                               | admin,admin-product-images       | —                            |
| POST   | `/admin/products/{product_id}/images`                               | admin,admin-product-images       | —                            |
| DELETE | `/admin/products/{product_id}/images/{image_id}`                    | admin,admin-product-images       | —                            |
| GET    | `/admin/products/{product_id}/relations`                            | admin,admin-products             | —                            |
| PUT    | `/admin/products/{product_id}/relations`                            | admin,admin-products             | —                            |
| POST   | `/admin/qa/{kind}/{item_id}/moderate`                               | admin,admin-retention            | —                            |
| POST   | `/admin/refunds/execute`                                            | admin,admin-refunds              | —                            |
| GET    | `/admin/rfq/jobs`                                                   | admin                            | —                            |
| POST   | `/admin/rfq/jobs/{job_id}/close`                                    | admin                            | write_admin                  |
| GET    | `/admin/roles`                                                      | admin-roles                      | —                            |
| POST   | `/admin/roles`                                                      | admin-roles                      | write_admin                  |
| DELETE | `/admin/roles/{key}`                                                | admin-roles                      | write_admin                  |
| PATCH  | `/admin/roles/{key}`                                                | admin-roles                      | write_admin                  |
| DELETE | `/admin/roles/{key}/users/{user_id}`                                | admin-roles                      | write_admin                  |
| PUT    | `/admin/roles/{key}/users/{user_id}`                                | admin-roles                      | write_admin                  |
| GET    | `/admin/search-insights/ask-cost`                                   | admin,admin-search-insights      | —                            |
| GET    | `/admin/search-insights/top-terms`                                  | admin,admin-search-insights      | —                            |
| GET    | `/admin/search-insights/zero-results`                               | admin,admin-search-insights      | —                            |
| GET    | `/admin/service-providers`                                          | admin                            | —                            |
| GET    | `/admin/services`                                                   | admin-catalog-oversight          | —                            |
| PATCH  | `/admin/services/{service_id}/status`                               | admin                            | write_admin                  |
| GET    | `/admin/support/log`                                                | admin,admin-support              | —                            |
| GET    | `/admin/support/lookup`                                             | admin,admin-support              | —                            |
| POST   | `/admin/support/send`                                               | admin,admin-support              | —                            |
| DELETE | `/admin/translations/overrides`                                     | admin-translations               | write_admin                  |
| GET    | `/admin/translations/overrides`                                     | admin-translations               | —                            |
| PUT    | `/admin/translations/overrides`                                     | admin-translations               | write_admin                  |
| GET    | `/admin/trials`                                                     | admin,admin-trials               | —                            |
| POST   | `/admin/trials/{business_id}`                                       | admin,admin-trials               | —                            |
| GET    | `/admin/vendor-plans`                                               | admin,admin-vendor-plans         | —                            |
| POST   | `/admin/vendor-plans`                                               | admin,admin-vendor-plans         | —                            |
| DELETE | `/admin/vendor-plans/{plan_key}`                                    | admin,admin-vendor-plans         | —                            |
| PATCH  | `/admin/vendor-plans/{plan_key}`                                    | admin,admin-vendor-plans         | —                            |
| GET    | `/admin/vendors`                                                    | admin,admin-vendors              | —                            |
| GET    | `/admin/vendors/{vendor_id}/kyc`                                    | admin,admin-vendors              | —                            |
| GET    | `/admin/vendors/{vendor_id}/plan`                                   | admin,admin-vendor-plans         | —                            |
| PUT    | `/admin/vendors/{vendor_id}/plan`                                   | admin,admin-vendor-plans         | —                            |
| DELETE | `/admin/vendors/{vendor_id}/plan/override`                          | admin,admin-vendor-plans         | —                            |
| PUT    | `/admin/vendors/{vendor_id}/plan/override`                          | admin,admin-vendor-plans         | —                            |
| PATCH  | `/admin/vendors/{vendor_id}/status`                                 | admin,admin-vendors              | —                            |
| POST   | `/analytics/collect`                                                | analytics                        | analytics_collect_ip         |
| POST   | `/analytics/identify`                                               | analytics                        | analytics_identify_user      |
| POST   | `/ask`                                                              | ask                              | write_standard               |
| GET    | `/ask/quota`                                                        | ask                              | —                            |
| POST   | `/auth/guard/otp-quota`                                             | auth-guard                       | write_sensitive              |
| POST   | `/beta/feedback`                                                    | beta                             | write_standard               |
| GET    | `/beta/gate`                                                        | beta                             | —                            |
| GET    | `/beta/invites`                                                     | beta                             | —                            |
| POST   | `/beta/invites`                                                     | beta                             | write_admin                  |
| POST   | `/beta/redeem`                                                      | beta                             | write_sensitive              |
| POST   | `/business/apply`                                                   | business                         | write_sensitive              |
| GET    | `/business/status`                                                  | business                         | —                            |
| GET    | `/cart`                                                             | cart                             | —                            |
| POST   | `/cart/items`                                                       | cart                             | write_cart                   |
| DELETE | `/cart/items/{listing_id}`                                          | cart                             | write_cart                   |
| PATCH  | `/cart/items/{listing_id}`                                          | cart                             | write_cart                   |
| POST   | `/cart/items/{listing_id}/save-for-later`                           | cart                             | write_cart                   |
| POST   | `/cart/merge`                                                       | cart                             | write_cart                   |
| POST   | `/cart/reorder/{order_id}`                                          | cart                             | write_sensitive              |
| POST   | `/cart/revalidate`                                                  | cart                             | write_cart                   |
| POST   | `/cart/rfq/{rfq_id}/accept`                                         | cart                             | write_cart                   |
| POST   | `/cart/tickets`                                                     | cart                             | write_cart                   |
| DELETE | `/cart/tickets/{line_id}`                                           | cart                             | write_cart                   |
| GET    | `/catalog/listings`                                                 | catalog                          | —                            |
| GET    | `/catalog/listings/{listing_id}`                                    | catalog                          | —                            |
| GET    | `/categories`                                                       | categories                       | —                            |
| GET    | `/categories/events`                                                | categories                       | —                            |
| GET    | `/categories/events/presentation`                                   | categories                       | —                            |
| GET    | `/categories/presentation`                                          | categories                       | —                            |
| GET    | `/categories/services`                                              | categories                       | —                            |
| GET    | `/categories/services/presentation`                                 | categories                       | —                            |
| GET    | `/chats`                                                            | contacts                         | —                            |
| GET    | `/chats/{thread_id}/messages`                                       | contacts                         | —                            |
| POST   | `/chats/{thread_id}/messages`                                       | contacts                         | social_write                 |
| GET    | `/checkout/groups/{group_id}`                                       | checkout                         | —                            |
| POST   | `/checkout/session`                                                 | checkout                         | write_payment                |
| GET    | `/checkout/session/{session_id}`                                    | checkout                         | —                            |
| POST   | `/checkout/steps/contact`                                           | checkout                         | write_checkout_step          |
| POST   | `/checkout/steps/contact/phone-otp`                                 | checkout                         | write_sensitive              |
| DELETE | `/checkout/steps/coupon`                                            | checkout                         | write_standard               |
| POST   | `/checkout/steps/coupon`                                            | checkout                         | write_sensitive              |
| POST   | `/checkout/steps/fulfilment`                                        | checkout                         | write_checkout_step          |
| DELETE | `/checkout/steps/gift`                                              | checkout                         | write_standard               |
| PUT    | `/checkout/steps/gift`                                              | checkout                         | write_standard               |
| POST   | `/checkout/steps/payment`                                           | checkout                         | write_payment                |
| GET    | `/checkout/steps/payment-options`                                   | checkout                         | —                            |
| POST   | `/clips`                                                            | clips                            | write_sensitive              |
| GET    | `/clips/feed`                                                       | clips                            | —                            |
| GET    | `/clips/{clip_id}`                                                  | clips                            | —                            |
| GET    | `/clips/{clip_id}/comments`                                         | clips                            | —                            |
| POST   | `/clips/{clip_id}/comments`                                         | clips                            | write_sensitive              |
| DELETE | `/clips/{clip_id}/like`                                             | clips                            | write_standard               |
| POST   | `/clips/{clip_id}/like`                                             | clips                            | write_standard               |
| GET    | `/clips/{clip_id}/ranking`                                          | clips                            | —                            |
| POST   | `/clips/{clip_id}/report`                                           | clips                            | write_sensitive              |
| POST   | `/clips/{clip_id}/view`                                             | clips                            | write_standard               |
| GET    | `/contacts`                                                         | contacts                         | —                            |
| POST   | `/contacts/discover-phones`                                         | contacts                         | social_write                 |
| GET    | `/contacts/requests`                                                | contacts                         | —                            |
| POST   | `/contacts/requests`                                                | contacts                         | social_write                 |
| POST   | `/contacts/requests/{request_id}/accept`                            | contacts                         | social_write                 |
| POST   | `/contacts/requests/{request_id}/ignore`                            | contacts                         | social_write                 |
| DELETE | `/contacts/{user_id}`                                               | contacts                         | social_write                 |
| POST   | `/contacts/{user_id}/block`                                         | contacts                         | social_write                 |
| POST   | `/contacts/{user_id}/report`                                        | contacts                         | social_write                 |
| GET    | `/deals`                                                            | retention                        | —                            |
| GET    | `/directory`                                                        | directory                        | —                            |
| GET    | `/directory/{slug}`                                                 | directory                        | —                            |
| GET    | `/directory/{slug}/elsewhere`                                       | directory                        | —                            |
| GET    | `/discovery/home`                                                   | discovery                        | —                            |
| GET    | `/discovery/popular-searches`                                       | discovery                        | —                            |
| GET    | `/discovery/trending`                                               | discovery                        | —                            |
| GET    | `/disputes/orders/{order_id}`                                       | disputes                         | —                            |
| POST   | `/disputes/orders/{order_id}`                                       | disputes                         | write_standard               |
| GET    | `/disputes/vendor/mine`                                             | disputes                         | —                            |
| POST   | `/disputes/vendor/orders/{order_id}/evidence/sign`                  | disputes                         | write_sensitive              |
| GET    | `/disputes/{dispute_id}`                                            | disputes                         | —                            |
| POST   | `/disputes/{dispute_id}/escalate`                                   | disputes                         | write_standard               |
| POST   | `/disputes/{dispute_id}/resolve`                                    | disputes                         | write_standard               |
| POST   | `/disputes/{dispute_id}/respond`                                    | disputes                         | write_standard               |
| GET    | `/enquiries`                                                        | enquiries                        | —                            |
| POST   | `/enquiries`                                                        | enquiries                        | write_sensitive              |
| POST   | `/enquiries/{thread_id}/close`                                      | enquiries                        | write_standard               |
| GET    | `/enquiries/{thread_id}/messages`                                   | enquiries                        | —                            |
| POST   | `/enquiries/{thread_id}/messages`                                   | enquiries                        | write_sensitive              |
| GET    | `/events`                                                           | events                           | —                            |
| GET    | `/events/{event_id}/instances/{instance_id}/scan-sync`              | ticket-scan-sync                 | —                            |
| GET    | `/events/{slug}`                                                    | events                           | —                            |
| POST   | `/events/{slug}/access/unlock`                                      | events                           | write_sensitive              |
| GET    | `/events/{slug}/calendar.ics`                                       | events                           | —                            |
| GET    | `/events/{slug}/recommendations`                                    | recommendations                  | —                            |
| GET    | `/fingerprint`                                                      | health                           | —                            |
| POST   | `/flags/report`                                                     | flags                            | write_sensitive              |
| GET    | `/geo/search`                                                       | geo                              | —                            |
| GET    | `/health`                                                           | health                           | —                            |
| GET    | `/healthz`                                                          | health                           | —                            |
| POST   | `/home/ads/events`                                                  | home-feed                        | telemetry_views_ip           |
| GET    | `/home/feed`                                                        | home-feed                        | —                            |
| GET    | `/home/stream`                                                      | home-feed                        | —                            |
| GET    | `/internal/analytics/ingest-stats`                                  | internal-analytics               | —                            |
| POST   | `/internal/analytics/retention-tick`                                | internal-analytics               | internal_cron                |
| POST   | `/internal/analytics/rollup-tick`                                   | internal-analytics               | internal_cron                |
| GET    | `/internal/analytics/storage`                                       | internal-analytics               | —                            |
| POST   | `/internal/analytics/v2-retention-tick`                             | internal-analytics               | internal_cron                |
| POST   | `/internal/birthdays/tick`                                          | internal-birthdays               | internal_cron                |
| POST   | `/internal/digest`                                                  | internal-digest                  | internal_cron                |
| POST   | `/internal/dispatch/tick`                                           | internal-dispatch                | internal_cron                |
| POST   | `/internal/dispatch/web-push-tick`                                  | internal-dispatch                | internal_cron                |
| POST   | `/internal/embeddings/tick`                                         | internal-embeddings              | internal_cron                |
| POST   | `/internal/event-advance-debts/tick`                                | internal-event-advance-debts     | internal_cron                |
| POST   | `/internal/event-recurrence/tick`                                   | internal-event-recurrence        | internal_cron                |
| POST   | `/internal/event-refund-jobs/tick`                                  | internal-event-refund-jobs       | internal_cron                |
| POST   | `/internal/event-release/tick`                                      | internal-event-release           | internal_cron                |
| POST   | `/internal/funnel/abandon-tick`                                     | internal-funnel                  | internal_cron                |
| POST   | `/internal/gifts/redact-tick`                                       | internal-gifts                   | internal_cron                |
| POST   | `/internal/intake/expire-sessions`                                  | internal-intake                  | internal_cron                |
| GET    | `/internal/intake/metrics`                                          | internal-intake                  | —                            |
| POST   | `/internal/intake/purge-links`                                      | internal-intake                  | internal_cron                |
| POST   | `/internal/intake/purge-messages`                                   | internal-intake                  | internal_cron                |
| POST   | `/internal/job-completion/auto-confirm`                             | job-completion                   | internal_cron                |
| POST   | `/internal/jobs/expire-tick`                                        | internal-job-jobs                | internal_cron                |
| POST   | `/internal/logistics/sla-watch/tick`                                | internal-logistics               | internal_cron                |
| GET    | `/internal/n8n/abandoned-carts`                                     | internal-n8n                     | —                            |
| POST   | `/internal/n8n/abandoned-carts/tick`                                | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/dispatch-stale`                                      | internal-n8n                     | —                            |
| POST   | `/internal/n8n/dispatch-stale/tick`                                 | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/kyc-stalled`                                         | internal-n8n                     | —                            |
| POST   | `/internal/n8n/kyc-stalled/tick`                                    | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/low-stock`                                           | internal-n8n                     | —                            |
| POST   | `/internal/n8n/low-stock/tick`                                      | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/onboarding-nudges`                                   | internal-n8n                     | —                            |
| POST   | `/internal/n8n/onboarding-nudges/tick`                              | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/payout-failures`                                     | internal-n8n                     | —                            |
| POST   | `/internal/n8n/payout-failures/tick`                                | internal-n8n                     | internal_cron                |
| POST   | `/internal/n8n/preferred-badge/tick`                                | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/reports/ops-digest`                                  | internal-n8n-reports             | —                            |
| GET    | `/internal/n8n/reports/payout-prep`                                 | internal-n8n-reports             | —                            |
| GET    | `/internal/n8n/review-requests`                                     | internal-n8n                     | —                            |
| POST   | `/internal/n8n/review-requests/tick`                                | internal-n8n                     | internal_cron                |
| GET    | `/internal/n8n/stale-listings`                                      | internal-n8n                     | —                            |
| POST   | `/internal/n8n/stale-listings/tick`                                 | internal-n8n                     | internal_cron                |
| POST   | `/internal/order-jobs/auto-confirm`                                 | internal-order-jobs              | internal_cron                |
| POST   | `/internal/order-jobs/auto-release`                                 | internal-order-jobs              | internal_cron                |
| POST   | `/internal/order-jobs/cancel-unanswered`                            | internal-order-jobs              | internal_cron                |
| POST   | `/internal/order-jobs/cancel-unpaid`                                | internal-order-jobs              | internal_cron                |
| POST   | `/internal/order-jobs/expire-unaccepted`                            | internal-order-jobs              | internal_cron                |
| POST   | `/internal/order-jobs/refund-late-collections`                      | internal-order-jobs              | internal_cron                |
| POST   | `/internal/payment-sweeper/tick`                                    | internal-payment-sweeper         | internal_cron                |
| POST   | `/internal/payouts/execute`                                         | internal-payouts                 | internal_cron                |
| POST   | `/internal/payouts/retry`                                           | internal-payouts                 | internal_cron                |
| POST   | `/internal/payouts/tick`                                            | internal-payouts                 | internal_cron                |
| POST   | `/internal/points/sweep`                                            | internal-points                  | internal_cron                |
| POST   | `/internal/privacy/export-purge-tick`                               | internal-privacy                 | internal_cron                |
| POST   | `/internal/reconciliation/daily-report`                             | internal-reconciliation          | internal_cron                |
| POST   | `/internal/reconciliation/door-poll-tick`                           | internal-reconciliation          | internal_cron                |
| POST   | `/internal/reconciliation/poll-tick`                                | internal-reconciliation          | internal_cron                |
| POST   | `/internal/reconciliation/webhook-drain-tick`                       | internal-reconciliation          | internal_cron                |
| POST   | `/internal/release-job/tick`                                        | internal-release-job             | internal_cron                |
| POST   | `/internal/retention/alerts-tick`                                   | internal-retention               | internal_cron                |
| POST   | `/internal/review-aggregate/tick`                                   | internal-review-aggregate        | internal_cron                |
| POST   | `/internal/sentry-test`                                             | internal-sentry-test             | internal_cron                |
| POST   | `/internal/stock-sweeper/tick`                                      | internal-stock-sweeper           | internal_cron                |
| POST   | `/internal/sweepers/cart-reservations`                              | internal-sweepers                | internal_cron                |
| POST   | `/internal/sweepers/clip-callbacks` | internal-sweepers | internal_cron |
| POST   | `/internal/sweepers/daily-summary`                                  | internal-sweepers                | internal_cron                |
| POST   | `/internal/sweepers/escrow`                                         | internal-sweepers                | internal_cron                |
| POST   | `/internal/sweepers/expired-licences`                               | internal-sweepers                | internal_cron                |
| POST   | `/internal/tickets/issue-tick`                                      | tickets                          | internal_cron                |
| POST   | `/internal/tickets/release-tick`                                    | tickets                          | internal_cron                |
| POST   | `/internal/vendor-digest/weekly`                                    | internal-vendor-digest           | internal_cron                |
| GET    | `/invoices/download`                                                | invoices                         | —                            |
| GET    | `/invoices/{order_id}`                                              | invoices                         | —                            |
| GET    | `/invoices/{order_id}/signed-url`                                   | invoices                         | —                            |
| GET    | `/jobs`                                                             | jobs                             | —                            |
| POST   | `/jobs`                                                             | jobs                             | write_standard               |
| GET    | `/jobs/{job_id}`                                                    | jobs                             | —                            |
| POST   | `/jobs/{job_id}/cancel`                                             | jobs                             | write_standard               |
| POST   | `/jobs/{job_id}/complete`                                           | job-completion                   | write_standard               |
| POST   | `/jobs/{job_id}/confirm`                                            | job-completion                   | write_standard               |
| GET    | `/jobs/{job_id}/payments`                                           | job-completion                   | —                            |
| GET    | `/jobs/{job_id}/quotes`                                             | quotes                           | —                            |
| POST   | `/jobs/{job_id}/quotes`                                             | quotes                           | write_standard               |
| POST   | `/jobs/{job_id}/quotes/{quote_id}/accept`                           | rfq-engagement                   | write_standard               |
| POST   | `/kyc/bootstrap`                                                    | kyc                              | write_sensitive              |
| PATCH  | `/kyc/draft`                                                        | kyc                              | write_standard               |
| POST   | `/kyc/resubmit`                                                     | kyc                              | write_sensitive              |
| GET    | `/kyc/status`                                                       | kyc                              | —                            |
| POST   | `/kyc/submit`                                                       | kyc                              | write_sensitive              |
| POST   | `/listings/import`                                                  | listing-import                   | write_standard               |
| POST   | `/listings/import/preview`                                          | listing-import                   | write_standard               |
| GET    | `/listings/import/template`                                         | listing-import                   | —                            |
| GET    | `/me/follows`                                                       | follows                          | —                            |
| GET    | `/me/follows/feed`                                                  | retention                        | —                            |
| POST   | `/me/free-bookings/{booking_id}/cancel`                             | service-booking                  | write_standard               |
| GET    | `/me/handle`                                                        | contacts                         | —                            |
| PUT    | `/me/handle`                                                        | contacts                         | social_write                 |
| GET    | `/me/listing-alerts`                                                | retention                        | —                            |
| POST   | `/me/listing-alerts`                                                | retention                        | write_standard               |
| DELETE | `/me/listing-alerts/{alert_id}`                                     | retention                        | write_standard               |
| GET    | `/me/notifications`                                                 | notifications                    | —                            |
| POST   | `/me/notifications/read-all`                                        | notifications                    | notifications_write          |
| POST   | `/me/notifications/seen`                                            | notifications                    | notifications_write          |
| GET    | `/me/notifications/unseen-count`                                    | notifications                    | —                            |
| POST   | `/me/notifications/{notification_id}/read`                          | notifications                    | notifications_write          |
| GET    | `/me/phone-discovery`                                               | contacts                         | —                            |
| PUT    | `/me/phone-discovery`                                               | contacts                         | social_write                 |
| GET    | `/me/points`                                                        | points                           | —                            |
| PUT    | `/me/push-subscriptions`                                            | notifications                    | web_push_subscribe           |
| POST   | `/me/push-subscriptions/remove`                                     | notifications                    | web_push_subscribe           |
| GET    | `/me/qr`                                                            | contacts                         | —                            |
| GET    | `/me/saved-searches`                                                | retention                        | —                            |
| POST   | `/me/saved-searches`                                                | retention                        | write_standard               |
| DELETE | `/me/saved-searches/{search_id}`                                    | retention                        | write_standard               |
| PATCH  | `/me/saved-searches/{search_id}`                                    | retention                        | write_standard               |
| GET    | `/me/web-push`                                                      | notifications                    | —                            |
| POST   | `/media/kyc-doc/sign`                                               | media                            | write_sensitive              |
| POST   | `/media/sign`                                                       | media                            | write_sensitive              |
| GET    | `/merch/slots`                                                      | merch                            | —                            |
| GET    | `/offers/badges`                                                    | offers                           | —                            |
| GET    | `/offers/listing/{listing_id}`                                      | offers                           | —                            |
| POST   | `/orders`                                                           | orders                           | write_payment                |
| POST   | `/orders/{order_id}/confirm-received`                               | order-confirmation               | write_standard               |
| POST   | `/orders/{order_id}/evidence/sign`                                  | order-confirmation               | write_sensitive              |
| POST   | `/orders/{order_id}/report-problem`                                 | order-confirmation               | write_standard               |
| GET    | `/organiser/advance`                                                | organiser-advance                | —                            |
| POST   | `/organiser/advance/undertaking`                                    | organiser-advance                | write_standard               |
| GET    | `/organiser/events`                                                 | organiser-events                 | —                            |
| POST   | `/organiser/events`                                                 | organiser-events                 | write_standard               |
| GET    | `/organiser/events/{event_id}`                                      | organiser-events                 | —                            |
| PATCH  | `/organiser/events/{event_id}`                                      | organiser-events                 | write_standard               |
| GET    | `/organiser/events/{event_id}/affiliates`                           | organiser-event-ops              | —                            |
| POST   | `/organiser/events/{event_id}/affiliates`                           | organiser-event-ops              | write_standard               |
| POST   | `/organiser/events/{event_id}/cancel`                               | organiser-events                 | write_standard               |
| POST   | `/organiser/events/{event_id}/end`                                  | organiser-events                 | write_standard               |
| GET    | `/organiser/events/{event_id}/promos`                               | organiser-event-ops              | —                            |
| POST   | `/organiser/events/{event_id}/promos`                               | organiser-event-ops              | write_standard               |
| POST   | `/organiser/events/{event_id}/publish`                              | organiser-events                 | write_standard               |
| GET    | `/organiser/events/{event_id}/roster`                               | organiser-stats                  | —                            |
| GET    | `/organiser/events/{event_id}/roster.csv`                           | organiser-stats                  | —                            |
| GET    | `/organiser/events/{event_id}/stats`                                | organiser-stats                  | —                            |
| GET    | `/organiser/events/{event_id}/team`                                 | organiser-event-ops              | —                            |
| POST   | `/organiser/events/{event_id}/team`                                 | organiser-event-ops              | write_standard               |
| DELETE | `/organiser/events/{event_id}/team/{member_id}`                     | organiser-event-ops              | write_standard               |
| GET    | `/organiser/events/{event_id}/ticket-types`                         | ticket-types                     | —                            |
| POST   | `/organiser/events/{event_id}/ticket-types`                         | ticket-types                     | write_standard               |
| DELETE | `/organiser/ticket-types/{ticket_type_id}`                          | ticket-types                     | write_standard               |
| PATCH  | `/organiser/ticket-types/{ticket_type_id}`                          | ticket-types                     | write_standard               |
| GET    | `/organiser/ticket-types/{ticket_type_id}/allocations`              | ticket-types                     | —                            |
| PUT    | `/organiser/ticket-types/{ticket_type_id}/allocations`              | ticket-types                     | write_standard               |
| PUT    | `/organiser/ticket-types/{ticket_type_id}/early-bird`               | ticket-types                     | write_standard               |
| PUT    | `/organiser/ticket-types/{ticket_type_id}/price-tiers`              | ticket-types                     | write_standard               |
| GET    | `/organiser/ticket-types/{ticket_type_id}/pricing`                  | ticket-types                     | —                            |
| POST   | `/payments/cancel-attempt`                                          | payments                         | write_payment                |
| POST   | `/payments/card/session`                                            | payments-card                    | write_payment                |
| GET    | `/payments/card/{payment_id}/session`                               | payments-card                    | —                            |
| POST   | `/payments/card/{payment_id}/verify`                                | payments-card                    | write_payment                |
| POST   | `/payments/retry`                                                   | payments                         | write_payment                |
| GET    | `/payments/status`                                                  | payments                         | —                            |
| GET    | `/people/{handle}`                                                  | contacts                         | —                            |
| GET    | `/products/listings/{listing_id}/pickup-locations`                  | products                         | —                            |
| GET    | `/products/{slug}`                                                  | products                         | —                            |
| GET    | `/products/{slug}/comparison`                                       | comparison                       | —                            |
| GET    | `/products/{slug}/questions`                                        | retention                        | —                            |
| POST   | `/products/{slug}/questions`                                        | retention                        | write_sensitive              |
| GET    | `/products/{slug}/recommendations`                                  | recommendations                  | —                            |
| GET    | `/products/{slug}/related`                                          | products                         | —                            |
| GET    | `/products/{slug}/related-rails`                                    | products                         | —                            |
| GET    | `/provider/jobs`                                                    | quotes                           | —                            |
| GET    | `/public/config/areas`                                              | public-config                    | —                            |
| GET    | `/public/config/busy-mode`                                          | public-config                    | —                            |
| GET    | `/public/config/commission-rates`                                   | public-config                    | —                            |
| GET    | `/public/config/storefront`                                         | public-config                    | —                            |
| POST   | `/qa/{kind}/{item_id}/flag`                                         | retention                        | write_sensitive              |
| POST   | `/questions/{question_id}/answers`                                  | retention                        | write_sensitive              |
| POST   | `/quotes/{quote_id}/decline`                                        | quotes                           | write_standard               |
| POST   | `/quotes/{quote_id}/withdraw`                                       | quotes                           | write_standard               |
| GET    | `/readyz`                                                           | health                           | —                            |
| POST   | `/returns`                                                          | returns                          | write_standard               |
| GET    | `/returns/preview`                                                  | returns                          | —                            |
| GET    | `/returns/vendor`                                                   | returns                          | —                            |
| POST   | `/returns/{return_id}/respond`                                      | returns                          | write_standard               |
| GET    | `/reviews`                                                          | reviews                          | —                            |
| POST   | `/reviews`                                                          | reviews                          | write_standard               |
| GET    | `/reviews/order/{order_id}`                                         | reviews                          | —                            |
| GET    | `/reviews/vendor`                                                   | reviews                          | —                            |
| POST   | `/reviews/{review_id}/reply`                                        | reviews                          | write_standard               |
| GET    | `/rfq`                                                              | rfq                              | —                            |
| POST   | `/rfq`                                                              | rfq                              | write_sensitive              |
| GET    | `/rfq/{thread_id}`                                                  | rfq                              | —                            |
| GET    | `/rfq/{thread_id}/messages`                                         | rfq                              | —                            |
| POST   | `/rfq/{thread_id}/messages`                                         | rfq                              | write_sensitive              |
| POST   | `/rfq/{thread_id}/quote`                                            | rfq                              | write_sensitive              |
| POST   | `/rfq/{thread_id}/reject`                                           | rfq                              | write_standard               |
| GET    | `/search`                                                           | search                           | —                            |
| GET    | `/search/nearby`                                                    | search                           | —                            |
| GET    | `/search/suggest`                                                   | search                           | —                            |
| GET    | `/service-reviews`                                                  | service-reviews                  | —                            |
| POST   | `/service-reviews`                                                  | service-reviews                  | write_standard               |
| GET    | `/service-reviews/eligibility/{job_id}`                             | service-reviews                  | —                            |
| POST   | `/service-reviews/{review_id}/reply`                                | service-reviews                  | write_standard               |
| GET    | `/services`                                                         | services-listings                | —                            |
| POST   | `/services/{service_id}/book`                                       | service-booking                  | write_payment                |
| GET    | `/services/{service_id}/recommendations`                            | recommendations                  | —                            |
| POST   | `/services/{service_id}/request-free`                               | service-booking                  | write_standard               |
| GET    | `/services/{slug}`                                                  | services-listings                | —                            |
| POST   | `/telemetry/frontend-errors`                                        | telemetry                        | telemetry_frontend_errors_ip |
| POST   | `/telemetry/views`                                                  | telemetry                        | telemetry_views_ip           |
| POST   | `/tickets/checkout`                                                 | tickets                          | write_payment                |
| POST   | `/tickets/rsvp`                                                     | tickets                          | write_payment                |
| GET    | `/tickets/transfers/inbound`                                        | ticket-transfer                  | —                            |
| POST   | `/tickets/transfers/{transfer_id}/cancel`                           | ticket-transfer                  | write_standard               |
| POST   | `/tickets/transfers/{transfer_id}/claim`                            | ticket-transfer                  | write_standard               |
| POST   | `/tickets/verify`                                                   | ticket-verify                    | write_sensitive              |
| POST   | `/tickets/verify/batch`                                             | ticket-verify                    | write_sensitive              |
| POST   | `/tickets/verify/override`                                          | ticket-verify                    | write_sensitive              |
| GET    | `/tickets/{ticket_id}/transfer`                                     | ticket-transfer                  | —                            |
| POST   | `/tickets/{ticket_id}/transfer`                                     | ticket-transfer                  | write_standard               |
| GET    | `/vendor/ai-assist/catalog/{product_id}/options`                    | vendor-ai-assist                 | —                            |
| POST   | `/vendor/ai-assist/suggest`                                         | vendor-ai-assist                 | write_sensitive              |
| POST   | `/vendor/ai-assist/suggestions/{suggestion_id}/decision`            | vendor-ai-assist                 | write_standard               |
| GET    | `/vendor/analytics`                                                 | vendor-analytics                 | —                            |
| GET    | `/vendor/analytics/summary`                                         | vendor-analytics                 | —                            |
| GET    | `/vendor/businesses`                                                | vendor-branches                  | —                            |
| PATCH  | `/vendor/businesses/{business_id}`                                  | vendor-branches                  | write_sensitive              |
| POST   | `/vendor/businesses/{business_id}/branches`                         | vendor-branches                  | write_sensitive              |
| PUT    | `/vendor/businesses/{business_id}/branches/{branch_id}/evidence`    | vendor-branches                  | write_standard               |
| POST   | `/vendor/businesses/{business_id}/branches/{branch_id}/submit`      | vendor-branches                  | write_standard               |
| POST   | `/vendor/businesses/{business_id}/evidence/sign`                    | vendor-branches                  | write_sensitive              |
| GET    | `/vendor/businesses/{business_id}/staff`                            | vendor-branches                  | —                            |
| POST   | `/vendor/businesses/{business_id}/staff`                            | vendor-branches                  | write_sensitive              |
| DELETE | `/vendor/businesses/{business_id}/staff/{staff_id}`                 | vendor-branches                  | write_standard               |
| GET    | `/vendor/clips`                                                     | vendor-clips                     | —                            |
| GET    | `/vendor/clips/{clip_id}`                                           | vendor-clips                     | —                            |
| POST   | `/vendor/clips/{clip_id}/listings`                                  | vendor-clips                     | write_standard               |
| DELETE | `/vendor/clips/{clip_id}/listings/{listing_id}`                     | vendor-clips                     | write_standard               |
| GET    | `/vendor/clips/{clip_id}/stats`                                     | vendor-clips                     | —                            |
| GET    | `/vendor/collections`                                               | vendor-collections               | —                            |
| POST   | `/vendor/collections`                                               | vendor-collections               | write_standard               |
| DELETE | `/vendor/collections/{collection_id}`                               | vendor-collections               | write_standard               |
| GET    | `/vendor/collections/{collection_id}`                               | vendor-collections               | —                            |
| PATCH  | `/vendor/collections/{collection_id}`                               | vendor-collections               | write_standard               |
| PUT    | `/vendor/collections/{collection_id}/items`                         | vendor-collections               | write_standard               |
| GET    | `/vendor/coupons`                                                   | vendor-coupons                   | —                            |
| POST   | `/vendor/coupons`                                                   | vendor-coupons                   | write_standard               |
| PATCH  | `/vendor/coupons/{coupon_id}`                                       | vendor-coupons                   | write_standard               |
| GET    | `/vendor/delivery-terms`                                            | vendor-delivery                  | —                            |
| PATCH  | `/vendor/delivery-terms`                                            | vendor-delivery                  | write_sensitive              |
| POST   | `/vendor/devices`                                                   | vendor-devices                   | write_standard               |
| DELETE | `/vendor/devices/{device_id}`                                       | vendor-devices                   | write_standard               |
| PUT    | `/vendor/event-collaboration/organiser-settings`                    | event-collaboration              | event_collab_write           |
| GET    | `/vendor/event-collaboration/organisers`                            | event-collaboration              | —                            |
| GET    | `/vendor/event-collaboration/requests`                              | event-collaboration              | —                            |
| POST   | `/vendor/event-collaboration/requests`                              | event-collaboration              | event_collab_write           |
| GET    | `/vendor/event-collaboration/requests/{request_id}`                 | event-collaboration              | —                            |
| PATCH  | `/vendor/event-collaboration/requests/{request_id}`                 | event-collaboration              | event_collab_write           |
| POST   | `/vendor/event-collaboration/requests/{request_id}/approve`         | event-collaboration              | event_collab_write           |
| POST   | `/vendor/event-collaboration/requests/{request_id}/decline`         | event-collaboration              | event_collab_write           |
| POST   | `/vendor/event-collaboration/requests/{request_id}/publish`         | event-collaboration              | event_collab_write           |
| POST   | `/vendor/event-collaboration/requests/{request_id}/request-changes` | event-collaboration              | event_collab_write           |
| POST   | `/vendor/event-collaboration/requests/{request_id}/submit`          | event-collaboration              | event_collab_write           |
| GET    | `/vendor/event-collaboration/status`                                | event-collaboration              | —                            |
| GET    | `/vendor/extras`                                                    | vendor-extras                    | —                            |
| POST   | `/vendor/extras/requests`                                           | vendor-extras                    | write_standard               |
| POST   | `/vendor/extras/requests/{request_id}/accept`                       | vendor-extras                    | write_standard               |
| POST   | `/vendor/extras/requests/{request_id}/cancel`                       | vendor-extras                    | write_standard               |
| GET    | `/vendor/followers/count`                                           | follows                          | —                            |
| GET    | `/vendor/free-bookings`                                             | service-booking                  | —                            |
| POST   | `/vendor/free-bookings/{booking_id}/accept`                         | service-booking                  | write_standard               |
| POST   | `/vendor/free-bookings/{booking_id}/decline`                        | service-booking                  | write_standard               |
| POST   | `/vendor/intake/links/redeem`                                       | vendor-intake                    | write_sensitive              |
| GET    | `/vendor/intake/sessions`                                           | vendor-intake                    | —                            |
| GET    | `/vendor/intake/sessions/{session_id}`                              | vendor-intake                    | —                            |
| PATCH  | `/vendor/intake/sessions/{session_id}/draft`                        | vendor-intake                    | write_standard               |
| POST   | `/vendor/intake/sessions/{session_id}/link`                         | vendor-intake                    | write_sensitive              |
| POST   | `/vendor/intake/sessions/{session_id}/submit`                       | vendor-intake                    | write_sensitive              |
| GET    | `/vendor/licences`                                                  | vendor-licences                  | —                            |
| POST   | `/vendor/licences`                                                  | vendor-licences                  | vendor_licence_apply         |
| GET    | `/vendor/listings`                                                  | vendor-listings-manage           | —                            |
| POST   | `/vendor/listings`                                                  | vendor-listings                  | write_standard               |
| POST   | `/vendor/listings/bulk-price/apply`                                 | vendor-listings                  | write_standard               |
| POST   | `/vendor/listings/bulk-price/preview`                               | vendor-listings                  | write_standard               |
| GET    | `/vendor/listings/canonical-search`                                 | vendor-listings                  | —                            |
| GET    | `/vendor/listings/canonical/{product_id}`                           | vendor-listings                  | —                            |
| GET    | `/vendor/listings/categories`                                       | vendor-listings                  | —                            |
| GET    | `/vendor/listings/in-review-count`                                  | vendor-listings-manage           | —                            |
| GET    | `/vendor/listings/lookup/barcode/{barcode}`                         | vendor-listings                  | —                            |
| DELETE | `/vendor/listings/{listing_id}`                                     | vendor-listings-manage           | write_standard               |
| GET    | `/vendor/listings/{listing_id}`                                     | vendor-listings-manage           | —                            |
| PATCH  | `/vendor/listings/{listing_id}`                                     | vendor-listings-manage           | write_standard               |
| PUT    | `/vendor/listings/{listing_id}/barcode`                             | vendor-listings                  | write_standard               |
| POST   | `/vendor/listings/{listing_id}/images`                              | listing-images                   | write_standard               |
| GET    | `/vendor/listings/{listing_id}/images/dedup`                        | listing-images                   | —                            |
| PATCH  | `/vendor/listings/{listing_id}/images/reorder`                      | listing-images                   | write_standard               |
| DELETE | `/vendor/listings/{listing_id}/images/{image_id}`                   | listing-images                   | write_standard               |
| POST   | `/vendor/listings/{listing_id}/pause`                               | vendor-listings-manage           | write_standard               |
| GET    | `/vendor/listings/{listing_id}/stock`                               | vendor-listings-manage           | —                            |
| PATCH  | `/vendor/listings/{listing_id}/stock`                               | vendor-listings-manage           | write_standard               |
| POST   | `/vendor/listings/{listing_id}/unpause`                             | vendor-listings-manage           | write_standard               |
| GET    | `/vendor/listings/{listing_id}/variants`                            | vendor-listing-variants          | —                            |
| PUT    | `/vendor/listings/{listing_id}/variants`                            | vendor-listing-variants          | write_standard               |
| GET    | `/vendor/offers`                                                    | vendor-offers                    | —                            |
| POST   | `/vendor/offers`                                                    | vendor-offers                    | write_standard               |
| POST   | `/vendor/offers/preview`                                            | vendor-offers                    | write_standard               |
| DELETE | `/vendor/offers/{offer_id}`                                         | vendor-offers                    | write_standard               |
| GET    | `/vendor/offers/{offer_id}`                                         | vendor-offers                    | —                            |
| PATCH  | `/vendor/offers/{offer_id}`                                         | vendor-offers                    | write_standard               |
| GET    | `/vendor/orders/dashboard`                                          | vendor-orders                    | —                            |
| GET    | `/vendor/orders/queue`                                              | vendor-orders                    | —                            |
| GET    | `/vendor/orders/{order_id}`                                         | vendor-orders                    | —                            |
| POST   | `/vendor/orders/{order_id}/cod/confirm-collection`                  | cod,vendor-cod                   | write_payment                |
| POST   | `/vendor/orders/{order_id}/cod/refuse-collection`                   | cod,vendor-cod                   | write_payment                |
| POST   | `/vendor/orders/{order_id}/confirm`                                 | vendor-orders                    | write_standard               |
| GET    | `/vendor/orders/{order_id}/delivery`                                | order-delivery                   | —                            |
| POST   | `/vendor/orders/{order_id}/pack`                                    | vendor-orders                    | write_standard               |
| POST   | `/vendor/orders/{order_id}/ready-for-collection`                    | vendor-orders                    | write_standard               |
| POST   | `/vendor/orders/{order_id}/ready-for-pickup`                        | vendor-orders                    | write_standard               |
| POST   | `/vendor/orders/{order_id}/reject`                                  | vendor-orders                    | write_standard               |
| POST   | `/vendor/orders/{order_id}/ship`                                    | vendor-orders                    | write_standard               |
| GET    | `/vendor/orders/{order_id}/smart-invoice-no`                        | vendor-tax-ids                   | —                            |
| PUT    | `/vendor/orders/{order_id}/smart-invoice-no`                        | vendor-tax-ids                   | write_standard               |
| GET    | `/vendor/payouts`                                                   | vendor-payouts                   | —                            |
| GET    | `/vendor/payouts/history`                                           | vendor-payouts                   | —                            |
| POST   | `/vendor/payouts/method`                                            | vendor-payouts                   | write_payment                |
| GET    | `/vendor/payouts/statement`                                         | vendor-payouts                   | —                            |
| POST   | `/vendor/pickup/verify`                                             | pickup                           | write_sensitive              |
| GET    | `/vendor/plan`                                                      | vendor-plan                      | —                            |
| GET    | `/vendor/profile`                                                   | vendor-profile                   | —                            |
| PATCH  | `/vendor/profile`                                                   | vendor-profile                   | write_standard               |
| GET    | `/vendor/profile/tpin`                                              | vendor-tax-ids                   | —                            |
| PUT    | `/vendor/profile/tpin`                                              | vendor-tax-ids                   | write_standard               |
| GET    | `/vendor/services`                                                  | services-listings                | —                            |
| POST   | `/vendor/services`                                                  | services-listings                | write_standard               |
| PATCH  | `/vendor/services/{service_id}`                                     | services-listings                | write_standard               |
| GET    | `/vendor/services/{service_id}/packages`                            | service-packages                 | —                            |
| POST   | `/vendor/services/{service_id}/packages`                            | service-packages                 | write_standard               |
| POST   | `/vendor/services/{service_id}/packages/reorder`                    | service-packages                 | write_standard               |
| DELETE | `/vendor/services/{service_id}/packages/{package_id}`               | service-packages                 | write_standard               |
| PUT    | `/vendor/services/{service_id}/packages/{package_id}`               | service-packages                 | write_standard               |
| POST   | `/vendor/services/{service_id}/packages/{package_id}/archive`       | service-packages                 | write_standard               |
| GET    | `/vendor/sourcing/import-requests`                                  | vendor-sourcing                  | —                            |
| POST   | `/vendor/sourcing/import-requests`                                  | vendor-sourcing                  | write_standard               |
| POST   | `/vendor/sourcing/import-requests/{request_id}/cancel`              | vendor-sourcing                  | write_standard               |
| GET    | `/vendor/sourcing/listings`                                         | vendor-sourcing                  | —                            |
| PUT    | `/vendor/sourcing/listings/{listing_id}/made-in-zambia`             | vendor-sourcing                  | write_standard               |
| GET    | `/vendor/sourcing/profile`                                          | vendor-sourcing                  | —                            |
| PUT    | `/vendor/sourcing/profile`                                          | vendor-sourcing                  | write_standard               |
| GET    | `/vendor/sourcing/search`                                           | vendor-sourcing                  | —                            |
| DELETE | `/vendors/{vendor_id}/follow`                                       | follows                          | vendor_follow                |
| PUT    | `/vendors/{vendor_id}/follow`                                       | follows                          | vendor_follow                |
| GET    | `/vendors/{vendor_id}/licence-badge`                                | vendor-licences                  | —                            |
| POST   | `/webhooks/cloudinary`                                              | webhooks                         | webhook_cloudinary           |
| POST   | `/webhooks/lenco`                                                   | webhooks                         | —                            |
| POST   | `/webhooks/waha-intake`                                             | webhooks-waha-intake             | webhook_waha_intake          |
| GET    | `/webhooks/whatsapp`                                                | webhooks-whatsapp                | —                            |
| POST   | `/webhooks/whatsapp`                                                | webhooks-whatsapp                | —                            |

---

## n8n internal route checklist (Appendix B)

All workflows under `infra/n8n/` target `{{$env.API_URL}}` with `X-Internal-Token` (see each workflow's HTTP node). Cross-check **2026-12-10**: **45/45** URL paths resolve to OpenAPI operations (POST ticks unless noted).

---

_End of report. No code fixes applied (findings only). Sonnet review required before merge._
