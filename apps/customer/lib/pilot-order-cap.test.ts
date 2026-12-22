import { describe, expect, it } from "vitest";

import { checkoutTotalNgwee, isOverPilotOrderCap } from "./pilot-order-cap";

describe("isOverPilotOrderCap", () => {
  const cap = 100_000;

  it("blocks when total is over the cap", () => {
    expect(isOverPilotOrderCap(100_001, cap)).toBe(true);
  });

  it("allows exactly at the cap", () => {
    expect(isOverPilotOrderCap(100_000, cap)).toBe(false);
  });

  it("does not block when the cap is missing", () => {
    expect(isOverPilotOrderCap(500_000, null)).toBe(false);
    expect(isOverPilotOrderCap(500_000, undefined)).toBe(false);
    expect(isOverPilotOrderCap(500_000, 0)).toBe(false);
  });
});

describe("checkoutTotalNgwee", () => {
  it("includes delivery in the payable total", () => {
    expect(
      checkoutTotalNgwee({
        subtotalNgwee: 98_000,
        deliveryFeeNgwee: 5_000,
        platformFeeNgwee: 0,
      }),
    ).toBe(103_000);
    expect(isOverPilotOrderCap(103_000, 100_000)).toBe(true);
  });
});
