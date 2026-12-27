import { describe, expect, it } from "vitest";

import {
  checkoutTotalNgwee,
  isOverPilotOrderCap,
  pilotLimitRefusalMessage,
} from "./pilot-order-cap";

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

describe("pilotLimitRefusalMessage", () => {
  const templates = {
    order: "Max {limit}.",
    dailyCustomer: "Daily {limit}, {remaining} left.",
    dailyPlatform: "Try tomorrow.",
  };

  it("fills the amounts for each limit", () => {
    expect(
      pilotLimitRefusalMessage(templates, {
        limit: "order",
        limitNgwee: 100_000,
      }),
    ).toBe("Max K1,000.00.");
    expect(
      pilotLimitRefusalMessage(templates, {
        limit: "daily_customer",
        limitNgwee: 500_000,
        remainingNgwee: 25_000,
      }),
    ).toBe("Daily K5,000.00, K250.00 left.");
    expect(pilotLimitRefusalMessage(templates, { limit: "daily_platform" })).toBe("Try tomorrow.");
  });

  it("returns null rather than showing an unfilled sentence", () => {
    expect(pilotLimitRefusalMessage(templates, { limit: "order" })).toBeNull();
    expect(
      pilotLimitRefusalMessage(templates, {
        limit: "daily_customer",
        limitNgwee: 500_000,
      }),
    ).toBeNull();
    expect(pilotLimitRefusalMessage({}, { limit: "daily_platform" })).toBeNull();
  });
});
