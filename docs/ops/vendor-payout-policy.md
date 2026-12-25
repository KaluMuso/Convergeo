# Vendor payout policy and runbook (King, 7 Dec 2026)

Replaces the earlier "K200 daily" and "weekly Tuesday batch" ideas. There is no weekly/Friday payment day; payouts go by the next working day, Monday to Saturday, once the K300 threshold is reached (King, 14 Dec 2026; timing wording updated 25 Dec 2026).

## Policy

- When a vendor's **released** balance (past the 48h escrow hold) reaches **K300** (30000 ngwee) and the platform sends it by the next working day, Monday to Saturday, a payout of the **full balance** is queued.
- The Lenco transfer fee (currently **K8.50**, 850 ngwee) is **deducted from the payout**. Example: `Payout K150.00 − Transfer fee K8.50 = K141.50 sent to MTN ••9005`. Shown on the vendor dashboard, in the SMS/email/WhatsApp payout message and in the payout history. The monthly statement CSV still shows the gross payout; a fee column is a follow-up.
- Smaller balances roll over until they reach K300.
- **Offboarding vendor:** pay any balance **above the fee** (below K300 is fine). If balance ≤ fee, nothing is sent, the balance stays owed and an `audit_log` row `payout.balance_not_above_fee` flags admin.
- Customer-refund payouts are unchanged (platform pays the Lenco fee).
- **Approval:** auto-queue is built but OFF. Until King says "auto-payouts on" every payout is a manual, approved call. `PAYOUTS_ENABLED` stays **off between runs**.

## platform_config keys (no code change to tune; ngwee ints)

| key                         | default  | meaning                                                           |
| --------------------------- | -------- | ----------------------------------------------------------------- |
| `payout_threshold_ngwee`    | 30000    | auto-queue when released balance ≥ this                           |
| `payout_transfer_fee_ngwee` | 850      | Lenco fee per payout                                              |
| `payout_fee_bearer`         | `vendor` | `vendor` = deducted; `platform` = platform absorbs (no deduction) |
| `payout_auto_enabled`       | false    | true only after King says "auto-payouts on"                       |

Missing/invalid rows fall back to the defaults (auto OFF). Set a value (King runs it):

```sql
insert into platform_config (key, value) values ('payout_fee_bearer', '"platform"')
on conflict (key) do update set value = excluded.value;
```

(Check the `value` column type first; integers/booleans are stored as JSON numbers/booleans.)

## Ledger

`payout_executed` posts: debit `vendor_payable` gross; credit `platform_cash` gross − fee; credit `fees` fee. The actual Lenco fee is booked by the existing `lenco_fee` posting (debit `fees`, credit `platform_cash`). Net effect: `platform_cash` falls by exactly the gross, `fees` nets to zero when Lenco charges the configured fee. `payouts.amount_ngwee` is the **gross**; the fee is in `resolve_snapshot.payout_fee` (`fee_ngwee`, `net_ngwee`); the Lenco obligation/transfer is the **net**.

## Run a payout (manual, approved)

1. King approves the vendor and amount. Confirm the 48h hold has passed and the payout method is not on its 24h pause.
2. Set `PAYOUTS_ENABLED=true`, restart API, check health.
3. Due list (nothing is sent while `payout_auto_enabled` is false): `POST /internal/payouts/tick` → `awaiting_approval`, `threshold_ngwee`.
4. Send one: `POST /internal/payouts/execute {"vendor_id": "...", "amount_ngwee": null}` (null = full balance). Offboarding: add `"offboarding": true`.
5. Watch the payout reach `paid`; confirm `payouts.resolve_snapshot.payout_fee` and the vendor message show gross − fee = net.
6. Set `PAYOUTS_ENABLED=false` again and restart.

The K17.26 test payout is handled separately: set `payout_fee_bearer` to `platform` for that single run so the full amount is sent, then set it back to `vendor`.

## Failure paths

- `payout_not_above_fee` (409): balance ≤ fee; nothing sent, balance stays owed.
- Held / retry / reconcile flows are unchanged (`payout-held-row-recovery.md`); retries send the stored net amount, never gross.
