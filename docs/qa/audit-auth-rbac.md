# QA audit: Auth and RBAC (code review)

**Branch reviewed:** `master` at `9515ff892f7377be839ad4246e6542d3bb118db5`  
**Scope:** Inventory of roles and protected surfaces; API authz, tenancy isolation, admin gates, client-trusted identity fields, and state-machine bypasses. **Findings only** — no fixes applied.  
**Out of scope:** Production/staging execution, real accounts, live pentest.

---

## Role inventory

| Role / principal                                       | Where defined / loaded                                               | Used for                                                                                                                                        |
| ------------------------------------------------------ | -------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| **Anonymous**                                          | No bearer / invalid JWT                                              | Public catalog, discovery, guest cart (cookie), telemetry beacons, OTP quota guard.                                                             |
| **customer**                                           | `public.user_roles` (+ JWT `app_metadata.roles` for middleware only) | Account, checkout, orders, payments, notifications (`audience=customer`).                                                                       |
| **vendor** (owner)                                     | `user_roles` + **ownership** via `vendors.owner_user_id`             | Vendor app gate; API vendor routes use `require_role("vendor")` plus `_load_vendor_for_owner` / `require_vendor_scope` (DB ownership, not JWT). |
| **vendor staff** (event team: `manager`, `door`, etc.) | `event_team_members` / invites; **not** a portal `AppRole`           | Ticket scan / event ops; middleware does not recognise `vendor_staff` as a role key (see Finding F-07).                                         |
| **moderator**                                          | `user_roles`                                                         | API: `products.manage` + `vendors.manage` via `load_admin_permissions`; **not** admitted by `require_role("admin")` handlers (see F-03).        |
| **admin**                                              | `user_roles`                                                         | Broad admin permissions (except `audit.read`); admin app shell + `require_admin_scope` on most `/admin/*`.                                      |
| **superadmin**                                         | `user_roles`                                                         | Full `ADMIN_PERMISSIONS`; role management (`/admin/roles/*`).                                                                                   |
| **rbac_***                                             | `user_roles` + `admin_roles.permissions`                             | Fine-grained admin; route map in `app/core/auth.py` (`_ADMIN_ROUTE_PERMISSION_SPEC`).                                                           |
| **Service role**                                       | Server env only (`SUPABASE_SERVICE_ROLE_KEY`)                        | API internal writes, webhooks, RLS-bypassing mutations; never accepted from clients.                                                            |
| **Internal cron**                                      | Per-route `X-Internal-Token` (env-specific)                          | `/internal/*` job runners; fails closed in `staging`/`production` if default dev token left in place (`app/core/internal_token.py`).            |
| **Cloudflare Access JWT**                              | `Cf-Access-Jwt-Assertion` on admin origin                            | Edge gate on production admin app only; **not** authoritative RBAC (see F-06).                                                                  |

---

## Protected routes (Next.js middleware)

### Customer (`apps/customer/middleware.ts`)

- **Gate:** None by role. Session handling only: public GET paths use offline JWT verify (`verify: "local"`); all other paths use `updateSession` → `getUser()` + verified claims (`packages/auth/src/middleware.ts`).
- **Public segment allowlist:** `apps/customer/lib/public-routes.ts` (`p`, `search`, `checkout` is **not** public — full server session).
- **Account/checkout:** Protected in **Server Components** via `requireAuthenticatedAccount` / `getAccountAccessToken` (`apps/customer/app/[locale]/account/_components/account-server.ts`), not in edge middleware.

### Vendor (`apps/vendor/middleware.ts`)

- **Gate:** `resolveGatedRedirect("vendor", …)` except `/health`, password-recovery paths, login/otp/onboarding (`packages/auth/src/middleware.ts`).
- **Requires:** Authenticated user + `vendor` role in **verified JWT claims** (or onboarding paths without role).

### Admin (`apps/admin/middleware.ts`)

- **Gate 1 (production):** Verified Cloudflare Access JWT (`verifyCfAccessAssertion`); 403 if missing/invalid (`isProductionCfAccessRequired()`).
- **Gate 2:** `resolveGatedRedirect("admin", …)` with synthetic `admin` if claims include `superadmin`, `moderator`, or `rbac_*` pattern.
- **Bypasses:** `NEXT_PUBLIC_ADMIN_BYPASS=true` (non-production only); staging preview `/health` exception (`isStagingHealthCheckException`) — see F-06.
- **Exempt:** Login/otp, password recovery, permission-denied page, health (per rules above).

### API (FastAPI)

- **Authentication:** `Authorization: Bearer` → `get_current_user` loads **`user_roles` from DB** (`services/api/app/core/auth.py`).
- **Admin bulk router:** `app/routers/admin_base.py` — `require_admin_scope` + `enforce_registered_policy` on all nested `/admin` routes.
- **Standalone admin routers:** `admin_roles`, `admin_accounts`, `admin_audit_log`, `admin_catalog_oversight`, `cod.admin_router` — **do not** inherit `admin_base` dependencies (see F-05).
- **Mutating rate limits:** Registry + startup `assert_all_mutating_routes_covered` (`app/core/ratelimit_policies.py`).
- **Authz matrix CI:** `services/api/tests/test_authz_matrix.py` classifies every route (public / signed-link / internal / role).

---

## Checklist summary

| Check                                                  | Result                                                                                                                                                                                                                                                        |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| (1) Mutating API routes: authz + Pydantic + rate limit | **Mostly enforced** via dependencies, `StrictModel`/`BaseModel`, and `POLICIES` registry; explicit public mutators are listed in `PUBLIC_OPEN_ROUTES` in `test_authz_matrix.py`. Exceptions noted in findings (guest cart, webhooks, telemetry).              |
| (2) Vendor A ↮ vendor B / customer A ↮ customer B      | **API pattern:** owner checks on orders, payments, account, vendor orders (`customer_id` / `_assert_vendor_owns_order`). **DB:** RLS matrix in CI (`tests/rls/test_matrix.py`). Cross-owner IDOR is CI-tested at API guard layer via authz matrix deny cells. |
| (3) Admin-only vs vendor/customer tokens               | **API:** `/admin/*` gated; vendor/customer receive 403 on admin routes (authz matrix). **Admin app:** CF Access + role shell; API still enforces `user_roles`.                                                                                                |
| (4) Client-sent role / user_id / vendor_id             | **Vendor scope:** resolved from DB ownership (`app/media/authz.py`, vendor routers). **Team add:** `body.user_id` only after event owner check (`organiser_event_ops.py`). Admin mutations take target ids in path/body with admin authz.                     |
| (5) Guarded state machines                             | **Orders/payments/KYC/disputes:** guarded services used in primary flows. **Exceptions:** direct `status` updates in cart RFQ accept, some listing/enquiry/job paths (findings below).                                                                        |

---

## Findings

### F-01 — Merch draft preview token defaults to guessable value

| Field                           | Value                                                                                                                                                                                                                                                                       |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **High** (if `MERCH_PREVIEW_TOKEN` unset in production); **Medium** in environments where default is unchanged                                                                                                                                                              |
| **Location**                    | `services/api/app/routers/admin_merch.py:24`, `:124-125`, `:636-642`                                                                                                                                                                                                        |
| **Steps to reproduce**          | 1. Call `GET /merch/slots?merch_preview=draft` without authentication. 2. Compare response to unauthenticated `GET /merch/slots` — drafts included when query matches `_preview_token()`.                                                                                   |
| **Expected**                    | Draft home/mega-menu slots only visible to operators who obtained a high-entropy secret from admin.                                                                                                                                                                         |
| **Actual**                      | `_preview_token()` returns `os.environ.get("MERCH_PREVIEW_TOKEN", DEFAULT_PREVIEW_TOKEN)` with `DEFAULT_PREVIEW_TOKEN = "draft"`. Anyone who knows the default can read draft merchandising on the public route whitelisted in `test_authz_matrix.py` (`GET /merch/slots`). |
| **Suggested verification test** | Contract test: with `MERCH_PREVIEW_TOKEN` unset, `merch_preview=draft` must **not** set `include_drafts=True`; integration test with env set to random value rejects wrong query param.                                                                                     |

---

### F-02 — RFQ accept mutates `rfq_threads.status` outside RFQ state machine

| Field                           | Value                                                                                                                                                                                                                                                                                                    |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Medium**                                                                                                                                                                                                                                                                                               |
| **Location**                    | `services/api/app/routers/cart.py:2015`                                                                                                                                                                                                                                                                  |
| **Steps to reproduce**          | 1. As customer A, obtain a quoted RFQ thread id. 2. `POST /cart/rfq/{rfq_id}/accept` with valid cart context. 3. Observe DB/service call sets `rfq_threads.status` to `"accepted"` via direct `.update()` rather than a guarded transition helper (cf. `services/api/app/routers/rfq.py` guarded paths). |
| **Expected**                    | RFQ status changes only through guarded functions with audit and invalid-transition rejection (project convention #4).                                                                                                                                                                                   |
| **Actual**                      | Single-field `.update({"status": "accepted"})` with no optimistic lock / transition guard in this path.                                                                                                                                                                                                  |
| **Suggested verification test** | Parallel accept / cancel race test; assert second writer gets 409 or no-op per RFQ state machine rules.                                                                                                                                                                                                  |

---

### F-03 — `moderator` persona blocked on KYC mutation endpoints despite moderation remit

| Field                           | Value                                                                                                                                                                                                                                                                         |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **High** (role design / ops); **Low** (security — fails closed)                                                                                                                                                                                                               |
| **Location**                    | `services/api/app/routers/admin_kyc.py:757-979` (e.g. `:761` `require_role("admin")` on `start-review`, `approve`, `reject`, …)                                                                                                                                               |
| **Steps to reproduce**          | 1. Mint JWT for user with **only** `moderator` in `user_roles` (no `admin`). 2. `POST /admin/kyc/{id}/approve` with valid body. 3. Receive **403** despite `load_admin_permissions` granting `products.manage` / `vendors.manage` to moderators.                              |
| **Expected**                    | Moderators (or `rbac_*` with `vendors.manage`) can perform KYC queue actions mapped in `_ADMIN_ROUTE_PERMISSION_SPEC` when using `require_admin_scope` alone.                                                                                                                 |
| **Actual**                      | Handler-level `require_role("admin")` admits only `admin`/`superadmin` and `rbac_*` **if** route exists in permission map; **`moderator` is never admitted**. Same pattern appears on other admin handlers (`admin_flags.py`, `admin_logistics.py`, `admin_orders.py`, etc.). |
| **Suggested verification test** | Extend `test_authz_matrix.py` ALLOW row for `Persona.MODERATOR` on `POST /admin/kyc/{kyc_record_id}/approve` **or** document moderator as read-only; align with product intent.                                                                                               |

---

### F-04 — Admin catalog oversight bypasses `require_admin_scope` and granular RBAC

| Field                           | Value                                                                                                                                                                                                                                                                                          |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Medium**                                                                                                                                                                                                                                                                                     |
| **Location**                    | `services/api/app/routers/admin_catalog_oversight.py:14`, `:26-28`                                                                                                                                                                                                                             |
| **Steps to reproduce**          | 1. Authenticate as `rbac_*` operator with only `services.read` (no `admin` role). 2. `GET /admin/services`. 3. **403** — endpoint uses `require_role("admin", "superadmin")` only. 4. Contrast with `GET /admin/catalog/services` on `admin_base` which uses permission map (`services.read`). |
| **Expected**                    | Consistent RBAC: operators with `services.read` / `inventory.read` reach oversight boards per `_ADMIN_ROUTE_PERMISSION_SPEC`.                                                                                                                                                                  |
| **Actual**                      | Standalone router; coarse `admin`/`superadmin` role check; not mounted on `admin_base`.                                                                                                                                                                                                        |
| **Suggested verification test** | Authz matrix entry for `/admin/services` and `/admin/inventory` with `rbac_services` fixture — expect ALLOW if policy intends parity with catalog control.                                                                                                                                     |

---

### F-05 — Subset of `/admin` routers skip shared `require_admin_scope` dependency

| Field                           | Value                                                                                                                                                                                                                |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Improvement** (defense-in-depth); security impact depends on per-route checks                                                                                                                                      |
| **Location**                    | `services/api/app/routers/admin_roles.py:23-27`, `admin_accounts.py:37-41`, `admin_audit_log.py:33`, `admin_catalog_oversight.py:14`, `services/api/app/routers/cod.py:205-212`                                      |
| **Steps to reproduce**          | Inspect routers: they define `prefix="/admin"` (or `/admin/orders`) without `Depends(require_admin_scope)` on the `APIRouter`. Rely on per-handler `require_role` / `require_route_permission` / `get_current_user`. |
| **Expected**                    | All `/admin/*` routes inherit the same default gate (`admin_base`) so new endpoints cannot ship with only rate limiting.                                                                                             |
| **Actual**                      | Split mounting model; new handler on these routers could forget role dependency while still registering rate-limit policy.                                                                                           |
| **Suggested verification test** | Lint or extend authz matrix trip-wire: any path starting `/admin/` must classify as `ROLE` or stricter, never `PUBLIC_OPEN`.                                                                                         |

---

### F-06 — Admin app: CF Access bypass and dev admin bypass flags

| Field                           | Value                                                                                                                                                                                                                                   |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Medium** (misconfiguration); **Low** when env correct                                                                                                                                                                                 |
| **Location**                    | `apps/admin/middleware.ts:382-384`, `:117-130`, `:153-167`, `:169-190`                                                                                                                                                                  |
| **Steps to reproduce**          | **Dev:** set `NEXT_PUBLIC_ADMIN_BYPASS=true`, `NODE_ENV=development` — CF Access and role gate skipped. **Preview:** Vercel preview + `NEXT_PUBLIC_DEPLOYMENT_PLANE=staging` — unauthenticated `GET /en/health` allowed without CF JWT. |
| **Expected**                    | Production admin origin always requires CF Access + Supabase session + admin-like role; health exception only on documented preview plane.                                                                                              |
| **Actual**                      | Implementation matches comments; risk is **operational** (wrong env on a prod deployment). API remains protected independently.                                                                                                         |
| **Suggested verification test** | Deployment checklist test: `isProductionCfAccessRequired()` true ⇒ middleware returns 403 without `cf-access-jwt-assertion` on non-exempt paths.                                                                                        |

---

### F-07 — `vendor_staff` (and similar) not in middleware `AppRole` set

| Field                           | Value                                                                                                                                                                      |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Low**                                                                                                                                                                    |
| **Location**                    | `packages/auth/src/roles.ts:4-13`, `packages/auth/src/roles.test.ts:156-160`                                                                                               |
| **Steps to reproduce**          | Issue JWT whose `app_metadata.roles` includes `vendor_staff`. Middleware `getRolesFromClaims` filters it out. User is treated as without `vendor` at the edge.             |
| **Expected**                    | If product introduces delegated vendor staff logins, portal gates should recognise them or staff use customer app + API-only capabilities.                                 |
| **Actual**                      | Only `customer`, `vendor`, `admin`, `superadmin`, `moderator`, and `rbac_*` match `isAppRole`. Event door/manager flows use API + `event_team_members`, not a portal role. |
| **Suggested verification test** | Document in RBAC matrix; when staff portal is added, extend `AppRole` + hook + tests together.                                                                             |

---

### F-08 — Public customer pages: offline JWT may show stale roles in UI

| Field                           | Value                                                                                                                                                                                                                                                     |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Low**                                                                                                                                                                                                                                                   |
| **Location**                    | `apps/customer/middleware.ts:82-86`, `packages/auth/src/middleware.ts:186-401`                                                                                                                                                                            |
| **Steps to reproduce**          | 1. User holds valid access token with `vendor` in claims. 2. Admin revokes `vendor` in `user_roles` (DB). 3. User browses public PDP (`verify: "local"`) before token expires. Middleware may still see `vendor` in claims; API calls use fresh DB roles. |
| **Expected**                    | Sensitive actions always denied by API; UI hints ideally match DB.                                                                                                                                                                                        |
| **Actual**                      | By design for cacheability; API is authoritative (`auth.py` reloads roles).                                                                                                                                                                               |
| **Suggested verification test** | E2E: revoke vendor role → public page must not call vendor APIs successfully; optional UI test for account menu after protected navigation refreshes session.                                                                                             |

---

### F-09 — Listing delete/pause uses direct `vendor_listings.status` update

| Field                           | Value                                                                                                                     |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Low**                                                                                                                   |
| **Location**                    | `services/api/app/routers/vendor_listings_manage.py:964-985`                                                              |
| **Steps to reproduce**          | Vendor deletes listing with open orders → `paused`; else `removed` via `.update({"status": ...})` after ownership checks. |
| **Expected**                    | Listing lifecycle may use dedicated guard if order/payment-grade rigidity is required.                                    |
| **Actual**                      | Ownership enforced; status transition is application-level, not order/payment state machine.                              |
| **Suggested verification test** | Vendor B token on vendor A `listing_id` → 404/403; concurrency test on double-delete.                                     |

---

### F-10 — Payment retry rate limiter fails open on infrastructure errors

| Field                           | Value                                                                                                               |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| **Severity**                    | **Improvement**                                                                                                     |
| **Location**                    | `services/api/app/routers/payment_status.py:362-378`                                                                |
| **Steps to reproduce**          | Simulate `bump_rate_counter` raising during `POST /payments/retry`. Handler logs warning and continues (fail-open). |
| **Expected**                    | Abuse resistance under load; product choice documented.                                                             |
| **Actual**                      | Availability-over-security for payment retry only.                                                                  |
| **Suggested verification test** | Mock rate-limit failure → request still processed; alert/metric on fail-open path.                                  |

---

## Routes intentionally without `get_current_user` (not defects)

Documented in `services/api/tests/test_authz_matrix.py` (`PUBLIC_OPEN_ROUTES`, `SIGNED_LINK_ROUTES`, internal/webhook classes): guest cart mutations, telemetry beacons, `POST /auth/guard/otp-quota`, `GET /invoices/download` (HMAC token), Lenco/WhatsApp webhooks (exempt rate-limit registry), `/internal/*` (shared secret).

---

## Existing automated coverage (for reviewers)

- `services/api/tests/test_authz_matrix.py` — route × persona guard layer.
- `services/api/tests/test_qa1_1095_endpoint_authz.py`, `test_money_authz_failure_paths.py` — sample IDOR/authz failure paths.
- `services/api/tests/rls/test_matrix.py` — Postgres RLS tenancy.
- Startup `assert_all_mutating_routes_covered(app)` — rate-limit registry completeness.

---

## Audit metadata

| Item          | Value                             |
| ------------- | --------------------------------- |
| Auditor       | Grok Build (cloud agent)          |
| Date          | 2026-12-10                        |
| Branch        | `cursor/qa-audit-auth-rbac-c53b`  |
| Files touched | `docs/qa/audit-auth-rbac.md` only |
