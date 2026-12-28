# Vergeo5 E2E suite (Playwright)

End-to-end coverage of the critical paths, run on a **Fast-3G / 360px** mobile
project (Chromium). This is a **standalone package** (`@vergeo/e2e`) — it is NOT
part of the pnpm workspace and has its own `package.json` / lockfile-free install
so it never perturbs app builds.

## Specs (critical paths)

| Spec                     | Path                                                                                                                            | Founder/staging-gated legs                                                                                                      |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `checkout-false-success` | pending/failed/unknown/COD/card honesty — **never** render unpaid as paid (S6/G4)                                               | default **payment-mock** (CI); live pay not required                                                                            |
| `critical-path`          | locale home → browse/search → PDP/cart → checkout branch matching env (G16)                                                     | sandbox MoMo settle (`E2E_DEPLOYED_TARGET` + `LENCO_SANDBOX`)                                                                   |
| `shop-checkout-momo`     | browse → search → PDP → cart → checkout → **MoMo pay** → confirmation → WhatsApp receipt                                        | Lenco sandbox charge (`LENCO_SANDBOX`), WhatsApp assertion (`WHATSAPP_MOCK`)                                                    |
| `shop-cod`               | PDP → cart → checkout → **Cash-on-Delivery** → confirmation                                                                     | approved customer OTP and staging origins; unexpected provider branch is blocked                                                |
| `vendor-sell`            | approved vendor → list → receive order → **ship**                                                                               | vendor OTP session (`E2E_TEST_PHONE`/`E2E_TEST_OTP`)                                                                            |
| `event-ticket`           | paid order → issued wallet ticket → **admission + duplicate rejection**; independent free RSVP scan                             | paid path (sandbox, buyer/vendor OTP, RLS read keys); free RSVP scan (vendor OTP + `E2E_TICKET_PIN`)                            |
| `pilot-cod-checkout`     | mock-API wizard: COD under the K500 cap -> next steps -> pay-on-delivery confirmation; COD above the cap explained, not offered | none (default **payment-mock**, no backend/OTP)                                                                                 |
| `e2e-checkout-contact`   | mock-API contact step for an account with no phone: refusals shown in plain words, then on to fulfilment                        | none (no backend/OTP; needs a dev server, or a `staging` build with `NEXT_PUBLIC_E2E_MOCK_SESSION=1`)                           |
| `pilot-cod-journey`      | real stack: guest -> search -> PDP -> cart -> OTP at checkout -> COD -> confirmation -> order tracking timeline                 | approved customer OTP + COD approvals (as `shop-cod`)                                                                           |
| `pilot-services-events`  | services RFQ post-job (mock `POST /jobs`); guest event ticket up to sign-in (events checkout is online-only, no COD)            | seeded event (strict mode fails if missing)                                                                                     |
| `pilot-vendor-admin`     | vendor orders inbox + payouts; admin order search + KYC queue; `test.fixme` for the missing pilot payouts-disabled message      | vendor OTP gate; admin needs `E2E_ADMIN_BASE_URL` + `E2E_ADMIN_TEST_EMAIL` + `E2E_ADMIN_TEST_PASSWORD` (not in hosted workflow) |
| `locale-smoke`           | en/bem/nya/fr/zh: home + seeded PDP render with no raw ICU placeholder, no printed message id, no next-intl console error       | seeded PDP (strict mode fails if missing)                                                                                       |
| `auth-otp`               | phone → request OTP → **verify → signed in**                                                                                    | verify leg (`E2E_TEST_PHONE`/`E2E_TEST_OTP`)                                                                                    |
| `staging-batch-q6`       | **@staging only** — organiser event + 3 tiers → buy → wallet QR → scan; beauty service book → release                           | `STAGING_QA_*` phones/OTPs; Lenco sandbox; same outbound approvals as MoMo legs (`playwright.staging.config.ts`)                |

`staging-batch-q6.spec.ts` is **not** in `fixtures/spec-classification.ts` and is filtered out of the default config via `grepInvert: /@staging/`. Run on staging only:

```bash
cd e2e
E2E_PRIVATE_CREDENTIAL_RUN=1 npx playwright test --config=playwright.staging.config.ts
```

A missing paid-ticket prerequisite **fails** integrated-staging and production-readiness certification. Local runs skip with an annotation. MoMo checkout is gated before checkout navigation, order placement, and `/payments/retry`; COD checkout gates its customer OTP and blocks an unexpected payment request. The browse-safe mock branch blocks checkout writes when an existing session mounts. OTP is gated before `/auth/v1/otp`. Approved sensitive POSTs reject HTTP redirects before the browser can follow them. Approval must bind the current GitHub run/attempt, exact SHA-verified staging handoff, canonical sandbox Supabase project, approved synthetic recipients or payer, and staging customer/API origins. Sandbox keys and test OTP codes never imply approval. The hosted workflow maps none of the approval variables, so its routine runs cannot initiate these outbound legs. No credentials are committed.

MoMo checkout also requires an explicit `LENCO_ENV=sandbox`, the sandbox flag and keys, a designated test number, and a buyer OTP before navigation or order placement. Missing evidence skips locally and fails strict hosted certification.

## Environment variables

| Var                                                                                                                | Purpose                                                                                                                                                                                                                                                                                                                       |
| ------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `E2E_BASE_URL`                                                                                                     | Customer app origin (staging deploy or `http://localhost:3000`).                                                                                                                                                                                                                                                              |
| `VERCEL_AUTOMATION_BYPASS_SECRET`                                                                                  | Vercel Deployment Protection bypass header for SSO-gated Preview URLs (CI secret; never commit).                                                                                                                                                                                                                              |
| `E2E_EXPECT_SHA` / `E2E_STRICT_SHA`                                                                                | Optional release-candidate SHA proof against `/health` `buildId` (strict in pre-release / integrated-staging).                                                                                                                                                                                                                |
| `E2E_VENDOR_BASE_URL` / `E2E_ADMIN_BASE_URL`                                                                       | Separate app origins. Default to customer for convenience — but in a strict certification run an unset/collapsed `E2E_VENDOR_BASE_URL` **fails**, it never falls back.                                                                                                                                                        |
| `E2E_LOCALE`                                                                                                       | Locale segment for `[locale]/` routing (default `en`).                                                                                                                                                                                                                                                                        |
| `E2E_THROTTLE`                                                                                                     | `0` disables Fast-3G throttling (default on).                                                                                                                                                                                                                                                                                 |
| `E2E_PAYMENT_MOCK`                                                                                                 | Force deterministic `/payments/status` + card-verify mocks (default on when sandbox creds absent).                                                                                                                                                                                                                            |
| `E2E_DEPLOYED_TARGET`                                                                                              | Prefer live target behaviour for critical-path settle (still requires sandbox creds for pay).                                                                                                                                                                                                                                 |
| `NEXT_PUBLIC_E2E_MOCK_SESSION`                                                                                     | Customer app flag (`1`) enabling Playwright-injected buyer session for payment-mock specs. **Dev/CI only.**                                                                                                                                                                                                                   |
| `E2E_SEED_RESET_URL` / `E2E_SEED_TOKEN`                                                                            | Deterministic, idempotent seed reset (staging-only, token-guarded).                                                                                                                                                                                                                                                           |
| `LENCO_SANDBOX` + `LENCO_SANDBOX_SECRET_KEY` / `_PUBLIC_KEY` / `_MOMO_NUMBER`                                      | Enables the live Lenco sandbox pay leg (**founder gate F9b**).                                                                                                                                                                                                                                                                |
| `LENCO_ENV`                                                                                                        | Must be explicitly `sandbox` for MoMo E2E checkout, including strict hosted certification.                                                                                                                                                                                                                                    |
| `WHATSAPP_MOCK` + `WHATSAPP_MOCK_OUTBOX_URL`                                                                       | Enables WhatsApp receipt assertions via the mock outbox.                                                                                                                                                                                                                                                                      |
| `E2E_TEST_PHONE` + `E2E_TEST_OTP`                                                                                  | Deterministic OTP for the verify + vendor/organiser legs.                                                                                                                                                                                                                                                                     |
| `STAGING_QA_CUSTOMER_PHONE` / `_OTP` (+ organiser + vendor)                                                        | Dedicated staging QA personas for `staging-batch-q6` only (never commit; use with `playwright.staging.config.ts`).                                                                                                                                                                                                            |
| `E2E_TICKET_PIN`                                                                                                   | Private run-issued free RSVP scanner PIN. The paid test reads its own purchased ticket PIN from the buyer wallet.                                                                                                                                                                                                             |
| `STAGING_SUPABASE_URL` + `STAGING_SUPABASE_ANON_KEY`                                                               | Authenticated, buyer-scoped, read-only RLS proof of paid order item → ticket linkage.                                                                                                                                                                                                                                         |
| `E2E_PAID_TICKET_PROVIDER_APPROVED`                                                                                | Explicit, ticket-specific provider approval for a separately authorized run; absent from hosted workflow by default.                                                                                                                                                                                                          |
| `E2E_MOMO_PROVIDER_APPROVED` / `E2E_OTP_RECIPIENT_APPROVED`                                                        | Explicit provider and synthetic-recipient approval. The MoMo one is absent from the hosted workflow. `E2E_OTP_RECIPIENT_APPROVED` is set only by ticking `approve_phone_signin_run` on a manual run of `e2e.yml` (off by default; a GitHub "Re-run" keeps the ticked box and is approved again under its new attempt number). |
| `E2E_APPROVED_RUN_ID` / `E2E_APPROVED_RUN_ATTEMPT`                                                                 | Must exactly match the current GitHub run and attempt; approval cannot silently carry into another run.                                                                                                                                                                                                                       |
| `E2E_APPROVED_CUSTOMER_PHONE` / `E2E_APPROVED_VENDOR_PHONE`                                                        | Must exactly match the canonical synthetic recipients before Auth may send an OTP.                                                                                                                                                                                                                                            |
| `E2E_APPROVED_MOMO_NUMBER` / `E2E_APPROVED_MOMO_RAIL` / `E2E_APPROVED_CUSTOMER_ORIGIN` / `E2E_APPROVED_API_ORIGIN` | Bind a separately approved sandbox payer, MTN rail, and exact deployed customer/API origins. Production Supabase, API and customer origins are rejected.                                                                                                                                                                      |
| `PW_CHROMIUM_PATH`                                                                                                 | Path to a pre-installed Chromium (skips download).                                                                                                                                                                                                                                                                            |

## Run locally

```bash
cd e2e
npm install --no-package-lock          # installs @playwright/test 1.56.1

# Against a local customer dev server (pnpm --filter customer dev on :3000):
E2E_BASE_URL=http://localhost:3000 \
PW_CHROMIUM_PATH=/opt/pw-browsers/chromium \
  npx playwright test --project=mobile-390

# Six projects total (fixtures/spec-classification.ts is the source of truth for
# which spec runs on which): mobile-360/390/430, tablet-768, desktop-1440 (the
# certification viewports) and fast-3g (throttled, performance/byte-budget specs
# only). mobile-390 is canonical — most specs run there and nowhere else.

# Discover specs without launching a browser:
npx playwright test --list
```

Browse and mock-payment flows run against a local dev server with seed data. Authenticated COD placement requires the approved customer OTP recipient and staging customer/API origins. The gated provider legs require staging + the secrets above.

## Journeys that run on every pull request

`journeys/` holds three browser journeys that need no staging, database or
payment provider: a signed-in buyer searches and orders with cash on delivery, a
shop accepts and sends an order, and an admin confirms a cash order. They run the
apps' development servers against `journeys/stub.mjs`, which stands in for
sign-in and the API with test data. CI runs them in
`.github/workflows/journeys.yml`; they are not a required check.

```bash
cd e2e
npx playwright test --config=playwright.journeys.config.ts
```

A screen that calls a new API route needs that route in `journeys/data/`; the
stub answers 404 to anything it does not know.

## Run on staging (CI)

`.github/workflows/e2e.yml` runs **nightly** (`schedule`) and on demand
(`workflow_dispatch`, with a `pre_release` input) against `E2E_BASE_URL`
(staging environment `STAGING_CUSTOMER_URL` mirrored in repository secret
`E2E_BASE_URL`). Missing URL **fails the workflow** (never a vacuous green skip).
An identity-aware preflight probe (`scripts/ci/e2e-staging-probe.mjs <portal>`)
runs once per **directly-navigated** portal — `customer` and `vendor` — before
any browser is installed. Each verifies `/{locale}/health` on its own origin
(`status=ok`, expected `app`, `env ∈ {staging,preview}`, `buildId` against the
release-candidate SHA), rejects Vercel SSO interstitials as `BLOCKED_EXTERNAL`,
and uses that Vercel project's own bypass secret
(`VERCEL_AUTOMATION_BYPASS_SECRET_{CUSTOMER,VENDOR}`, falling back to the
repository-wide `VERCEL_AUTOMATION_BYPASS_SECRET`). Both read the same
`E2E_EXPECT_SHA`, so they cannot certify different candidates. There is
deliberately **no admin probe**: no spec navigates the admin origin, and Deploy
staging proves admin independently.

For a release-quality baseline, pass the **immutable** Preview URLs rather than
the mutable `-git-staging-` branch aliases:

```
base_url        = https://convergeo-customer-<id>-vergeo-projects.vercel.app
vendor_base_url = https://convergeo-vendor-<id>-vergeo-projects.vercel.app
expect_sha      = <exact staging SHA>
pre_release     = true
```

Playwright sends `x-vercel-protection-bypass` per origin (see
`e2e/fixtures/test-base.ts`).
It installs Chromium, runs the suite, and uploads trace/video artifacts on
failure. It is **not** a required per-PR gate (staging-dependent).

## Founder / staging gate (F9b)

The paid ticket acceptance test selects the canonical paid event type, captures its minted order and item, charges that exact group through the existing MoMo retry API, and requires a successful payment, issued ticket, matching event/instance/type, buyer wallet entry, and organiser admission of that same ticket. The free RSVP scanner test remains independent. The ticket picker redirects to `/checkout?group=…`; the companion checkout UI patch handles that group, while the acceptance helper charges the captured order through the existing payment API.

The **full-green run against deployed staging with a real Lenco sandbox charge**
requires a reachable staging deploy, Lenco sandbox credentials, and explicit
ticket-specific provider approval (`E2E_PAID_TICKET_PROVIDER_APPROVED=1`). The
deploy and credentials are the **F9b founder gate**, not available in the build
env; the hosted workflow does not inject approval. Until separately authorized,
source-only checks validate structure (`--list`, typecheck, and mocked contracts);
provider-backed paid admission remains unrun and strict certification fails
closed when its prerequisites are absent.
