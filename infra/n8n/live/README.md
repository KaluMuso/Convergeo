# Live (prod) n8n exports

Portable copies of workflows that run on the production n8n instance, so the repo matches what is live.
They contain no credentials or tokens: credential ids are placeholders, `settings.errorWorkflow` is
instance-local (live value is the ops alert router), and `active` is false in the file (live is active).
Do NOT import over the live workflows; use these to rebuild or to review changes.

| File                                   | Live id          | Live version                         | Exported                         |
| -------------------------------------- | ---------------- | ------------------------------------ | -------------------------------- |
| prod-payment-reconciliation-crons.json | C1MpTNjrfLACMG3f | 71b5aef3-7e53-4017-9aaf-d601825be479 | 2026-12-11 (live updated 16:47Z) |
| prod-reservation-sweeper.json          | F25zEWiPoIveARys | d23060e7-e2a3-4d88-9794-e89a4d25f51b | 2026-12-11 (live updated 13:53Z) |

## 11 Dec 2026: retries on money ticks

Four HTTP POST ticks use `retryOnFail`, 3 tries, 5 s apart (poll, payment sweeper, daily report, stock sweeper). The webhook drain tick had retries too, but they were switched off at 16:47Z on 11 Dec (its 1-minute cadence is the retry; see the review doc), so its node keeps `maxTries: 3` with `retryOnFail: false`. Idempotency review: `docs/ops/n8n-retry-idempotency-review.md`.
