# Live (prod) n8n exports

Portable copies of workflows that run on the production n8n instance, so the repo matches what is live.
They contain no credentials or tokens: credential ids are placeholders, `settings.errorWorkflow` is
instance-local (live value is the ops alert router), and `active` is false in the file (live is active).
Do NOT import over the live workflows; use these to rebuild or to review changes.

| File | Live id | Live version | Exported |
|---|---|---|---|
| prod-payment-reconciliation-crons.json | C1MpTNjrfLACMG3f | 14f43ba8-9114-45b6-9931-8b159a01c2dc | 2026-12-11 (live updated 13:53Z) |
| prod-reservation-sweeper.json | F25zEWiPoIveARys | d23060e7-e2a3-4d88-9794-e89a4d25f51b | 2026-12-11 (live updated 13:53Z) |

## 11 Dec 2026: retries on money ticks
All five HTTP POST ticks now use `retryOnFail`, 3 tries, 5 s apart. This includes the webhook drain tick,
which was not on the original list. Idempotency review: `docs/ops/n8n-retry-idempotency-review.md`.
