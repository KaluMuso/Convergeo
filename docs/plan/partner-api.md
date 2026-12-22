# Partner API and ERP integrations: design

Status: DRAFT, design only. No implementation until King approves (19 Dec 2026). Target systems: SAP (Business One / S/4HANA Cloud), Odoo, Sage, QuickBooks. Nothing in this document changes production.

## 1. Goal

Let a vendor (or an integrator working for a vendor) connect their ERP or accounting system to Convergeo so that:

1. Orders and payments flow out to the ERP automatically (sales documents, receipts, reconciliation).
2. Stock and prices flow in from the ERP (no double entry).
3. Vendors without a connector can still use CSV export and scheduled files.

Non-goals for v1: customer PII bulk export, admin/platform-wide data, payout initiation, refunds, KYC, anything that moves money. The partner API is read-mostly and cannot move funds.

## 2. Principles (from locked conventions)

- Money: integer ngwee in every payload, plus an explicit `currency` field (`ZMW`) so the contract survives going global (see `internationalisation.md`). Never floats. ERP connectors convert to decimals on their side with a documented rule.
- Isolation: a key sees only its own vendor's data. Enforced twice: the API layer filters by the key's `vendor_id`, and database access uses the existing server-side service role with explicit vendor scoping plus RLS tests proving cross-vendor reads fail.
- Every mutating endpoint: authz check, Pydantic strict validation, rate limit, audit log row.
- Idempotency: every write takes an `Idempotency-Key`; every webhook carries a stable `event_id`.
- State machines: the partner API never UPDATEs statuses directly. Stock writes go through the existing guarded inventory functions (`services/inventory/adjustment.py`, vendor stock operations authority); order status changes are read-only for partners in v1.
- Secrets only in env or hashed in the DB; shown once at creation.

## 3. Surface overview

Versioned under `/partner/v1`, a new router set separate from the vendor-app routes so it has its own auth, rate limits, and OpenAPI document (`/partner/v1/openapi.json`, published at `docs/openapi/partner-v1.yaml` and checked in CI for drift).

| Group    | Method and path                                                                                                                   | Purpose                                                                                                                      |
| -------- | --------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Orders   | `GET /orders`, `GET /orders/{id}`                                                                                                 | List with `updated_since` cursor, status filter; lines, totals, tax, buyer delivery contact limited to what fulfilment needs |
| Payments | `GET /payments`, `GET /orders/{id}/payments`                                                                                      | Collections, fees, commission, hold/release state, payout reference                                                          |
| Payouts  | `GET /payouts`, `GET /payouts/{id}`                                                                                               | Read-only settlement data for reconciliation                                                                                 |
| Invoices | `GET /invoices`, `GET /invoices/{id}`, `GET /invoices/{id}/pdf`                                                                   | Receipt/invoice series, tax lines, TPIN, PDF                                                                                 |
| Products | `GET /listings`, `GET /listings/{id}`                                                                                             | The vendor's listings, SKU, price, state                                                                                     |
| Prices   | `PUT /listings/{id}/price`                                                                                                        | Optional, scope `listings:write`; subject to existing pricing bounds and approval rules                                      |
| Stock    | `GET /stock`, `POST /stock/adjustments`, `PUT /stock/{sku}`                                                                       | Absolute or delta stock per location; idempotent; goes through guarded inventory operations                                  |
| Webhooks | `GET/POST/DELETE /webhooks`, `POST /webhooks/{id}/test`, `GET /webhooks/{id}/deliveries`, `POST /webhooks/deliveries/{id}/replay` | Subscription management and delivery log                                                                                     |
| Exports  | `POST /exports`, `GET /exports/{id}`, `GET /exports/{id}/download`                                                                | Async CSV generation                                                                                                         |
| Meta     | `GET /me`, `GET /status`                                                                                                          | Key identity, scopes, rate-limit state, API version                                                                          |

SKU mapping: listings get an optional vendor-supplied `external_sku` and `external_ref` (indexed, unique per vendor). ERPs match on these, never on our UUIDs alone. Orders expose both `id` and a human `order_number`.

## 4. Authentication and keys

- Per-partner API keys, scoped per vendor. A "partner" is a row (`partner_clients`) owned by a vendor (self-service) or by an integrator org invited by one or more vendors (phase 2).
- Key format: `cvg_live_<random 32+ bytes base32>` / `cvg_test_…`. Only a SHA-256 hash (plus a short prefix for display) is stored. Shown once. Never logged.
- Header: `Authorization: Bearer <key>`. No query-string keys.
- Scopes (least privilege): `orders:read`, `payments:read`, `invoices:read`, `listings:read`, `listings:write`, `stock:read`, `stock:write`, `webhooks:manage`, `exports:create`. Default for a new key is read-only.
- Lifecycle: create, rotate (old key valid for a grace period up to 24h), revoke, expire (optional `expires_at`), last-used timestamp and IP, max 5 active keys per vendor. All actions audited and visible to the vendor and to admins.
- Optional IP allowlist per key (the same prod outbound-IP discipline the ops team already uses).
- Sandbox: `cvg_test_` keys hit the staging environment only; production keys are rejected there and vice versa.
- Who may create keys: verified vendors only (KYC approved), behind a platform flag `partner_api` (default OFF) and a per-vendor entitlement, so launch can be gated.
- Admin can suspend any key or all keys for a vendor instantly (kill switch in the admin app, audit-logged).

## 5. Rate limits and quotas

Per-key token bucket on the existing rate-limit layer (`core/ratelimit_policies.py`): default 60 requests/min and 10,000/day, lower for writes (`stock:write` 30/min), higher by arrangement. `429` with `Retry-After`. Export jobs: max 5 running per vendor. Response headers `X-RateLimit-*`. Bulk stock endpoint accepts up to 500 rows per call to avoid chatty clients.

## 6. Conventions

- Pagination: cursor-based (`?limit=100&cursor=…`), max 200. Stable ordering by `(updated_at, id)`. Incremental sync with `updated_since` (inclusive of a small overlap window; clients dedupe by `id`+`version`).
- Each resource has `id`, `version` (monotonic integer), `created_at`, `updated_at` (UTC ISO 8601). Lusaka time is a display concern only.
- Errors: one envelope `{ "error": { "code", "message", "request_id", "details" } }`, stable machine codes, no stack traces.
- Money: `{ "amount_ngwee": 123456, "currency": "ZMW" }`. Rates in basis points.
- Phones in E.164. Country codes ISO 3166-1.
- Versioning: URL major version; additive changes only inside v1; deprecation with 6 months notice and a `Sunset` header.
- `request_id` returned on every response and logged, for support.

## 7. Webhooks (outbound)

### 7.1 Events

| Event                                                     | Fired when                                                                                             |
| --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| `order.created`                                           | Order placed (any payment method)                                                                      |
| `order.status_changed`                                    | Any guarded order transition (accepted, shipped, delivered, completed, cancelled) with `from` and `to` |
| `payment.succeeded` / `payment.failed`                    | Collection reaches a terminal state                                                                    |
| `payment.held` / `payment.released`                       | Escrow hold and release                                                                                |
| `refund.created` / `refund.completed`                     | Ledger-orchestrated refunds                                                                            |
| `payout.initiated` / `payout.completed` / `payout.failed` | Vendor payouts                                                                                         |
| `invoice.issued`                                          | Receipt/invoice number allocated                                                                       |
| `stock.low` / `stock.changed`                             | Threshold crossed, or change made outside the API (customer purchase, vendor app edit)                 |
| `listing.updated`                                         | Price or state change                                                                                  |

Payload: `{ id (event_id), type, api_version, created_at, vendor_id, data: <same shape as GET resource> }`. Payloads are thin enough to avoid unnecessary PII; buyer contact only in `order.created` and only fulfilment fields.

### 7.2 Delivery

- Built on the existing outbox pattern (as `notification_outbox`): a `partner_webhook_outbox` row is written in the same transaction as the business change, so there is no event loss or phantom event.
- A worker delivers with a 10s timeout, HTTPS only, no redirects, SSRF protection (block private/link-local ranges, resolve then connect), max payload 256 KB.
- Retries with exponential backoff and jitter for 24 hours (about 12 attempts), the same horizon Lenco uses toward us. Then the delivery is marked failed and the vendor sees it in the delivery log; manual replay available. An endpoint failing continuously for 72h is auto-disabled with an email to the vendor.
- At-least-once delivery. Consumers dedupe on `event_id`. Ordering is best-effort per resource; consumers use `version` to ignore stale events.
- Signing: `Convergeo-Signature: t=<unix>,v1=<hex HMAC-SHA256(secret, t + "." + body)>`; reject if timestamp skew exceeds 5 minutes. A per-endpoint signing secret is shown once and can be rotated with an overlap window. Secrets stored encrypted.
- Delivery log retained 30 days (status code, latency, truncated response).

## 8. CSV export and file-based integration

For vendors whose ERP imports files (common for Sage and QuickBooks desktop):

- On-demand: vendor app and `POST /exports` generate files asynchronously: `orders`, `order_lines`, `payments`, `payouts`, `invoices`, `stock`, `listings`. Filters: date range, status. Files live in private storage, downloaded via short-lived signed URLs, deleted after 7 days.
- Scheduled: daily/weekly export to the vendor's email or an SFTP/S3 target is a possible phase 3 add-on; v1 offers download plus email link.
- Format: UTF-8 with BOM option, RFC 4180 CSV, ISO dates, amounts as decimal strings in major units in a `*_zmw` column AND integer `*_ngwee` column (explicit, documented; the decimal column is derived with `Decimal`, never float). Header names stable and versioned (`export_schema_version`).
- Templates: ready-made column mappings for QuickBooks (Online invoice and sales receipt import), Sage (general ledger and sales invoice import), Odoo (sale.order and account.move import), SAP B1 (Data Transfer Workbench column names). Only the column mapping ships; there is no ERP-side code on our side.
- Stock import: `POST /stock/import` takes the same CSV columns (`external_sku`, `location`, `quantity`, optional `mode=absolute|delta`), validates the whole file first, returns a per-row report, applies atomically per batch via guarded stock operations.

## 9. ERP connector approach

| ERP                              | Likely route in v1                                                                                | Notes                                                    |
| -------------------------------- | ------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| Odoo                             | Official-style module calling the REST API plus webhook receiver (Odoo controller); or n8n        | Odoo has easy HTTP and cron; strong fit for Zambian SMEs |
| QuickBooks (Online)              | n8n/Zapier-class workflow or integrator, mapping orders to sales receipts and payouts to deposits | Intuit OAuth lives on their side                         |
| Sage (50/Intacct/Business Cloud) | CSV import first; API connector by integrator later                                               | Varies by edition                                        |
| SAP B1 / S/4HANA                 | Integrator via Service Layer or middleware; we supply API + webhooks + sample mappings            | Larger clients, expect partner-led projects              |

We do not host ERP-specific adapters in our core in v1. Our job is a clean contract, sandbox, docs, Postman collection, and sample n8n workflows (n8n is already in the stack). We can publish first-party connectors later if demand justifies.

Accounting mapping guidance (documented, not enforced): order total = sales; platform commission and payout fee = expense lines; escrow hold = clearing account; payout = bank receipt; refunds = credit notes (CRN series). Tax lines come from the regime in the invoice (Turnover Tax now, VAT later per `internationalisation.md`).

## 10. Data model (additive, reversible; not in this PR)

- `partner_clients(id, vendor_id, name, status, created_by, created_at)`
- `partner_api_keys(id, partner_id, prefix, key_hash, scopes text[], ip_allowlist inet[], expires_at, last_used_at, last_used_ip, revoked_at)`
- `partner_webhook_endpoints(id, partner_id, url, events text[], secret_enc, status, disabled_reason)`
- `partner_webhook_outbox(id, endpoint_id, event_id, type, payload jsonb, attempt, next_attempt_at, state)` and `partner_webhook_deliveries` log
- `partner_exports(id, partner_id, kind, filters, status, file_path, expires_at)`
- `listings.external_sku`, `listings.external_ref` (unique per vendor where not null)
- Audit via the existing audit log path.
  All tables RLS-on with no client access; server role only; isolation tests per table. Migration names avoid auth/api/key/token/secret (gitleaks), for example `partner_integrations_foundation`.

## 11. Security and privacy

- Threats considered: key leakage (hash at rest, prefix display, rotation, IP allowlist, last-used alerts), cross-vendor access (double scoping plus tests), SSRF via webhook URLs, replay (timestamped signatures), enumeration (non-sequential ids, uniform 404), abuse and scraping (rate limits, anomaly alert to ops), PII minimisation (Zambia DPA: only data needed for fulfilment and accounting; buyers' phone/address limited and logged).
- Vendors are the data controller for their orders; the partner terms (a short legal text, needs counsel) define integrator responsibilities. Integrator access always requires the vendor's explicit grant and can be revoked.
- Money safety: no endpoint can initiate payouts, refunds, price changes outside bounds, or status changes. Stock writes are limited to guarded operations with audit and bounded deltas.
- Pen-test checklist and an Opus security review before any production enablement (money/security rule).

## 12. Observability and support

Per-key dashboards in the admin app (requests, errors, latency, webhook failures), alerts into the existing ops alert router, a vendor-facing "Integrations" page in the vendor app (keys, webhooks, recent deliveries, export history) built by Cursor under the glassy token rules and i18n keys. Public developer docs generated from OpenAPI, with a sandbox vendor seeded on staging.

## 13. Phasing (post-approval)

| Phase | Scope                                                                                                                                                      |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A     | Keys, scopes, `/me`, read endpoints for orders, payments, payouts, invoices, listings; OpenAPI and docs; admin kill switch; flag `partner_api` OFF in prod |
| B     | Webhooks with outbox, signing, retries, delivery log; vendor Integrations page                                                                             |
| C     | CSV exports with ERP column templates; stock import and `stock:write` through guarded operations                                                           |
| D     | Price writes, scheduled exports, integrator org accounts, first-party Odoo module or n8n templates                                                         |

Each phase: PR per pebble, failure-path tests (cross-vendor read denied, revoked key, expired key, scope missing, replayed webhook, bad signature, SSRF target rejected, rate limit hit, idempotent stock replay), staging soak, then King's word before any prod flag.

## 14. Open questions for King

1. Who is the first partner to design with (a vendor using Odoo/QuickBooks/Sage/SAP)? A real pilot shapes the mapping more than this document can.
2. Free for vendors, or an extra tied to vendor plans (D3 tiers)? Suggest: read access on Silver and above, writes on Gold, or a paid "integrations" extra.
3. Should integrators (accounting firms) get their own accounts that serve many vendors in phase D, or is vendor-owned keys enough for now?
4. Stock write via API: allowed to oversell-protect (reject below reserved quantity)? Recommendation: yes, reject.
5. Is a hosted sandbox on staging enough, or do you want public developer docs at a developer subdomain?
6. Counsel review for partner terms and DPA wording before any external partner gets a key.
