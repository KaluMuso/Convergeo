import type { PayoutBalances } from "./payouts-client";

/** Ledger-derived total earned (display only; matches the payouts screen). */
export function vendorTotalEarnedNgwee(balances: PayoutBalances): number {
  return (
    balances.escrow_held_ngwee +
    balances.released_available_ngwee +
    (balances.reserved_ngwee ?? 0) +
    balances.paid_out_ngwee
  );
}
