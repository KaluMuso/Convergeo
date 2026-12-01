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

## Setting the marker by hand no longer works

Since the destination pin (#1113), held rows created before it lack the pinned
destination and fail closed (`destination_changed_after_hold`) even with
`never_sent` set. Cancel and recreate is the only path; never clear a hold in SQL.

Fix a name mismatch by correcting KYC `legal_name`, not by clearing the hold in SQL.
