import { describe, expect, it } from "vitest";

import { vendorTotalEarnedNgwee } from "./vendor-total-earned";

import type { PayoutBalances } from "./payouts-client";

function balances(patch: Partial<PayoutBalances>): PayoutBalances {
  return {
    escrow_held_ngwee: 0,
    released_available_ngwee: 0,
    paid_out_ngwee: 0,
    payouts_blocked: false,
    payouts_paused: false,
    payout_hold_until: null,
    payout_msisdn: null,
    payout_rail: null,
    ...patch,
  };
}

describe("vendorTotalEarnedNgwee", () => {
  it("sums escrow, released, reserved and paid-out buckets", () => {
    expect(
      vendorTotalEarnedNgwee(
        balances({
          escrow_held_ngwee: 500,
          released_available_ngwee: 1_726,
          reserved_ngwee: 950,
          paid_out_ngwee: 200,
        }),
      ),
    ).toBe(3_376);
  });
});
