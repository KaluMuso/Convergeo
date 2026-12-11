# n8n retry idempotency review (11 Dec 2026)

Scope: the five prod ticks that got `retryOnFail` (3 tries, 5 s apart) on 11 Dec 13:53Z. Read-only review of
the live workflows (`infra/n8n/live/`) against the API handlers. No live edits were made.

Retry semantics: n8n retries on any error (timeout, 4xx, 5xx), not only network errors. A client timeout does
NOT stop the server, so a retry can overlap the first attempt still running. The error workflow (alert router)
fires once, after the last failed try, so alerts are not tripled; they arrive up to
tries x timeout + 10 s later (about 100 s for drain/stock, 190 s sweeper, 370 s daily report).

| Tick | Endpoint | Retry-safe? | Why |
|---|---|---|---|
| Stock sweeper (2 min) | /internal/stock-sweeper/tick | Yes | `release_reservation` is one `DELETE ... RETURNING` + restock CTE in a transaction; a second run finds no row, so no double restock. |
| Payment sweeper (10 min) | /internal/payment-sweeper/tick | Yes (by design) | Re-queries Lenco, then `apply_payment_status`; SUCCESS goes through the atomic `apply_prepaid_collection_success` RPC returning `applied`/`duplicate`; fee booking and receipts are documented idempotent. Never blind-expires. Makes no Lenco money-movement call (read-only query). |
| Reconciliation poll (30 min) | /internal/reconciliation/poll-tick | Yes (by design) | Same guarded transitions, per-payment error isolation, no money-out. |
| Webhook drain (1 min) | /internal/reconciliation/webhook-drain-tick | Yes, with one gap | Rows are marked `processed_at`; the guarded RPC dedupes SUCCESS. Gap below. |
| Daily report (02:00) | /internal/reconciliation/daily-report | Mostly | `reconciliation_reports.report_date` is UNIQUE; an existing report with the same `input_fingerprint` returns `created:false`. No email is sent by the endpoint. Gap below. |

No retried step sends a customer message, pays out, or calls a Lenco write endpoint, so double charges and
duplicate customer emails are not possible from retries alone.

## Risks
1. **Webhook drain can overlap itself (low).** Worst case a hung call is 3 x 30 s + 10 s = 100 s, longer than the
   1 min schedule, so two drains may run together. `process_webhook_event` reads `processed_at` then acts, with
   no row claim. Two concurrent drains could both apply the same event. The SUCCESS path is protected by the
   atomic RPC (`duplicate`), and FAILED goes through guarded transitions, but a duplicate `release_checkout_for_retry`
   / audit row is possible. A proper row claim needs a new column or lock
   (a migration), and `processed_at` cannot double as the claim because some paths deliberately leave a row unprocessed
   (for example a card receipt not yet verified). **Proposed fix (no migration): turn retry OFF on the drain node.**
   The tick runs every minute, so the next tick is the retry. Two tries is not enough: 2 x 30 s + 5 s still exceeds
   60 s. Apply with `update_workflow` op `setNodeSettings` on node "Webhook drain tick":
   `{retryOnFail: false}` (King's word needed; not applied).
2. **Daily report retry: no fix needed (corrected 11 Dec, second pass).** An earlier draft of this review said a slow
   retry could raise `ImmutableReportConflict` and cause a false P0. That is only the legacy `_persist_report`
   path. The prod path calls the `append_reconciliation_report_version` RPC (migration 20260930170000), which takes a
   per-date stream lock (`FOR UPDATE`), returns `created:false` for identical inputs, and otherwise appends a new
   version number. A retry (or an overlapping first attempt) therefore waits, then either dedupes or adds one more
   immutable version; no error, no overwrite. Cost: at most an extra report version for the day.
3. **Retries on non-transient errors (cosmetic).** A 401 Lenco IP allow-list rejection (the 5 Dec P0) is retried 3
   times: 3 harmless Lenco reads and a ~15 s delay on the P0 alert. Consider retrying only on timeouts/5xx.
4. **Alert router keys:** `F25zEWiPoIveARys|Stock sweeper tick` still matches the live node name, so the
   2nd-failure hold logic still works. Because retries absorb single blips, the "2 in a row" hold now effectively
   means 2 failed runs of 3 tries each.
5. **Repo drift:** `infra/n8n/reconciliation.json`, `reservation-sweeper.json` and `payment-sweeper.json` are older
   staging-style drafts and do not match live (different triggers, env tokens). The exact live export is in
   `infra/n8n/live/`. Header-auth credential name was not exposed by the n8n read API, so it is a placeholder.
