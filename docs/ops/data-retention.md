# Vergeo5 data retention & DPA handling

This document describes what happens when a customer exercises Zambia Data Protection Act (DPA) rights via **export** or **account deletion** (`POST /account/export`, `POST /account/delete`). It complements the public privacy policy at `/legal/privacy`.

## Summary

| Category                                                          | On deletion                                                                                                                                                                                    | Retention window                                                                                                                                                                                                                                                                                                                                                       | Reason                                                                          |
| ----------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| Profile name, phone, notification prefs                           | **Removed / anonymized**                                                                                                                                                                       | —                                                                                                                                                                                                                                                                                                                                                                      | No longer needed after account closure                                          |
| Saved addresses                                                   | **Hard-deleted**                                                                                                                                                                               | —                                                                                                                                                                                                                                                                                                                                                                      | Delivery PII; not required for tax/audit                                        |
| Orders, order items, checkout totals                              | **Retained, PII stripped**                                                                                                                                                                     | **7 years** after order completion                                                                                                                                                                                                                                                                                                                                     | ZRA audit trail, dispute evidence, platform reconciliation                      |
| Payments (amounts, rails, Lenco refs)                             | **Retained, PII redacted in `raw`**                                                                                                                                                            | **7 years**                                                                                                                                                                                                                                                                                                                                                            | Financial audit, chargeback/dispute support                                     |
| Invoices (series/number, amounts, VAT flags)                      | **Retained, customer PII redacted in `snapshot`**                                                                                                                                              | **7 years**                                                                                                                                                                                                                                                                                                                                                            | Sequential invoice integrity (ZRA-ready)                                        |
| Ledger transactions & postings                                    | **Untouched**                                                                                                                                                                                  | **7 years minimum**                                                                                                                                                                                                                                                                                                                                                    | Double-entry escrow audit; amounts/accounts immutable                           |
| Reviews (rating retained)                                         | **Body/photos cleared**                                                                                                                                                                        | Life of anonymized order record                                                                                                                                                                                                                                                                                                                                        | Verified-purchase integrity without personal commentary                         |
| Disputes / returns evidence                                       | **Evidence paths cleared**                                                                                                                                                                     | Case metadata while order retained                                                                                                                                                                                                                                                                                                                                     | Remove uploaded PII while preserving case outcome                               |
| Auth login (`auth.users`)                                         | **Removed or permanently banned**                                                                                                                                                              | —                                                                                                                                                                                                                                                                                                                                                                      | Re-login must be impossible                                                     |
| WhatsApp messages customers send us (`whatsapp_inbound_messages`) | **Text and phone number cleared on account deletion**                                                                                                                                          | **90 days**, then the row is deleted (STOP/START rows are kept as proof of the opt-out; their phone number and message id are cleared on account deletion) by `POST /internal/privacy/whatsapp-inbound-purge-tick` (n8n `whatsapp-inbound-purge.json`, daily 04:00 UTC, imported inactive)                                                                             | Customers' message text is personal data; kept only long enough to answer them. |
| Notifications we send (`notification_outbox`)                     | **Number, email, text and message id cleared on account deletion**; messages still waiting for the person are cancelled. Waiting messages to others (a courier, a gift recipient) still go out | Finished ones: details cleared after **90 days** by `POST /internal/privacy/notification-purge-tick` (n8n `notification-purge.json`, daily 04:30 UTC, imported inactive). Template, channel and result stay, for counts. Case records (order help, return intent), support conversations and feedback are not cleared by age; how long to keep them is King's decision | Delivery details are personal data; the result alone is not.                    |
| Export JSON bundles (Storage)                                     | **Auto-expire via short-lived signed URL**                                                                                                                                                     | **15 minutes** download window; objects **auto-purged daily** by `POST /internal/privacy/export-purge-tick` (bundles older than `DATA_EXPORT_TTL_HOURS`, default 24h)                                                                                                                                                                                                  | Transient DPA portability artefact                                              |

## Deleted vs anonymized-and-retained

### Hard-deleted

- All rows in `addresses` for the user.
- Notification channel preferences on `profiles.notif_prefs`.
- Login capability: Supabase Auth user is deleted when FK constraints allow; otherwise the account is **banned indefinitely** and phone/email credentials are stripped so re-authentication is impossible.

### Anonymized but retained

- **`profiles`**: `display_name` → `Deleted User`, `phone` → null, `notif_prefs` → `{}`, `deleted_at` set. Row kept because `orders.customer_id` references `auth.users` with `ON DELETE RESTRICT`.
- **`orders`**: monetary fields, status history, vendor linkage, and IDs unchanged; `address_id` and `delivery_zone` cleared.
- **`order_items`**, **`checkout_groups`**: unchanged amounts/qty snapshots (product titles are catalog snapshots, not customer PII).
- **`payments`**, **`invoices`**: transactional amounts and references kept; nested JSON snapshots redacted.
- **`reviews`**: star rating kept for aggregate vendor metrics; free-text body and photo paths cleared.
- **`disputes`**, **`returns`**: status/lane/amount metadata kept; private evidence object paths cleared.
- **`ledger_*`**: **never modified** on customer deletion — required for escrow reconciliation and tax audit.

### Never exported to the customer bundle

- **`ledger_accounts`**, **`ledger_transactions`**, **`ledger_postings`**: service-role-only; not customer-readable under RLS. Export covers customer-visible financial artefacts (`payments`, `invoices`) only.

## Export flow

1. Authenticated customer calls `POST /account/export`.
2. API reads all RLS-scoped tables via the **user-token Supabase client** (proves the caller owns the rows).
3. JSON bundle uploaded to the **`private-artifacts`** bucket at `data-exports/{user_id}/{export_id}.json`.
4. API returns a **signed download URL** valid for **900 seconds (15 minutes)**.

## Deletion flow (confirmation friction)

1. Customer types the exact phrase **`DELETE MY ACCOUNT`**.
2. Customer enters a **fresh SMS OTP** sent to their registered phone (re-auth).
3. On success, server (service-role, explicit `user_id` filter):
   - deletes addresses;
   - anonymizes profile + order-linked PII;
   - redacts invoice/payment JSON snapshots;
   - clears review/dispute/return evidence;
   - removes or permanently bans the Auth user.

Deletion is **idempotent**: repeat requests after `profiles.deleted_at` is set are safe no-ops.

## Legal / operational notes

- **ZRA**: seven-year retention aligns with common Zambian tax record-keeping practice; legal counsel to confirm final policy (F4).
- **Child accounts**: not supported at launch; deletion path assumes adult account holder.
- **Vendor accounts**: this pebble covers **customer** DPA flows only; vendor KYC artefacts follow separate retention in the private KYC bucket (admin-reviewed, not customer-exported here).

## Analytics & event-table retention (automated sweep)

The flows above cover **customer-initiated** export/deletion. Separately, the analytics/event tables carry a **person-link** (who did what) that must not outlive its usefulness. A daily sweep NULLs those links past a **30-day** window while keeping the anonymized aggregates (terms, funnel stages, event counts, money):

| Table              | Person-link cleared past 30 days                      | Kept                                                            |
| ------------------ | ----------------------------------------------------- | --------------------------------------------------------------- |
| `search_query_log` | `user_id` → NULL                                      | `normalized_term`, `entity_counts`, `zero_result`, `usd_micros` |
| `funnel_events`    | `customer_id` → NULL; `snapshot.customer_id` stripped | `stage`, `checkout_group_id`, money in `snapshot`               |
| `analytics_events` | `user_id` + `session_id` → NULL                       | `event_type`, `entity_*`, `props`                               |

- **Sweeper:** `app/services/analytics/retention.py::sweep_analytics_retention` — idempotent (a second run touches nothing) and service-role. Reuses `search_log.trim_search_pii` for the search table.
- **Schedule:** `POST /internal/analytics/retention-tick` (shared `X-Internal-Token`), driven daily by n8n `infra/n8n/analytics-retention.json` at 03:00 UTC (the workflow pins `settings.timezone: "UTC"`).
- **analytics_v2 (Convergeo Intelligence 1A-07):** the same workflow then calls `POST /internal/analytics/v2-retention-tick`, a no-op unless feature flag `analytics_v2_collect` or `analytics_v2_rollups` is ON (collecting raw events without purging would break the 30-day window). When ON it, in batches of 5,000: **hard-deletes** `analytics_event_log` rows older than 30 days (so v2 person links never outlive the window and no NULLing UPDATE is needed); deletes `listing_view_dedup` keys older than 2 days (they only dedupe within their own UTC day); sets `search_query_log.term = normalized_term` for rows older than 30 days; and (OD-10) applies `analytics_search_daily_purge`: search-demand rows of terms below the k-threshold (k = 5 distinct sessions in the calendar month) are deleted after 30 days, and terms that met k are kept for 13 whole months, then deleted. Days are Africa/Lusaka reporting days (OD-9). The 30-day search-log trim also NULLs `search_query_log.analytics_session_id` (OD-8). DB impact: `GET /internal/analytics/storage` (alert at 70% of the Supabase Free 500 MB quota, FC-1). Plan: `docs/plan/intelligence/stage1-plan.md`.
- **analytics_v2 sign-in links (Convergeo Intelligence 1A-08, OD-2):** `analytics_session_links(session_id, user_id, linked_at)` ties an anonymous v2 session to the customer after sign-in (`POST /analytics/identify`, flag `analytics_v2_collect`, never for opted-out visitors). The same v2 retention tick **hard-deletes** links older than 30 days; the row cascades on account deletion. Raw events are never back-filled with `user_id`.
- **Daily rollups (Convergeo Intelligence 1B-01):** `infra/n8n/analytics-rollup.json` (02:15 UTC, before the sweep) calls `POST /internal/analytics/rollup-tick`, also a no-op unless `analytics_v2_rollups` is ON. It recomputes every day of the last 7 with no successful run, plus yesterday, into `analytics_daily_rollup` (long format) and `analytics_search_daily` (redacted, normalized terms only; k-threshold applied when read). These hold aggregates only — no ids, no raw terms — and are kept; they are recomputable from raw data for 30 days. Sessions use a 30-minute idle rule and the session end is always an estimate (last event seen). Runs are logged in `analytics_rollup_runs`.
- **Window:** 30 days — matches the documented `search_query_log` window. Nothing tax-bound lives in these tables (orders/payments/invoices keep their own 7-year retention above).
- **Separate concerns (not this sweeper):** `ask_usage`/`ask_spend_monthly` are quota/spend accounting keyed to the billing month (not swept here); `notification_outbox` delivery payloads (which can hold a phone) are cleared on account deletion (`app/services/notifications/erase.py`); old ones are cleared after 90 days by `POST /internal/privacy/notification-purge-tick`, not by the analytics sweep.

## Related code

- Analytics retention sweeper: `services/api/app/services/analytics/retention.py` (tick: `services/api/app/routers/internal_analytics.py`)
- API router: `services/api/app/routers/privacy.py`
- Customer UI: `apps/customer/app/[locale]/account/privacy/page.tsx`
- Privacy policy: `apps/customer/app/[locale]/(marketing)/legal/privacy/page.tsx`
