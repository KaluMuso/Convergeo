# Payouts held before dispatch: recovery for rows created before #1112

Applies to payout rows held for `name_mismatch` that were created **before** the
fix in #1112 (for example the vergeo-tech staging payout). They have no
`dispatch.state`, so after the hold is cleared the retry sweeper treats them as
possibly sent, looks the transfer up at Lenco, gets "Transfer was not found" and
parks the row as `manual_review` / `not_found_after_dispatch`. Nothing was sent.
Do not loosen the sweeper: the missing marker is also what protects rows that
really did reach Lenco.

Rows created after #1112 carry `dispatch={"state":"never_sent"}` and need none of this.

## Preferred: cancel and recreate

1. Fix the cause (for example the KYC `legal_name`, so it matches the name Lenco resolves).
2. Cancel the held payout row (it has no ledger legs; confirm none exist first).
3. Run `POST /internal/payouts/execute` again. The new row gets the marker and a fresh name check.

## Only if recreating is not possible: set the marker once

Only with proof it was never sent:

1. Look the transfer up at Lenco by the row's `lenco_reference`; it must return "not found". Any other answer means stop and treat it as possibly sent.
2. Confirm `provider_reference`, `provider_status` and `last_error` are absent from `resolve_snapshot`.
3. Set `resolve_snapshot.dispatch = {"state":"never_sent"}` and `retry_attempts = 0` once, clear the hold, then run `POST /internal/payouts/retry`.

Never do this on prod without King's OK. Fix a name mismatch by correcting KYC `legal_name`, not by clearing the hold in SQL.
