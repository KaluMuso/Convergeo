import { describe, expect, it } from "vitest";

import {
  exceedsPilotOrderCap,
  fillPilotOrderLimitTemplate,
  pilotOrderCapNgwee,
} from "./pilot-order-cap";

describe("pilotOrderCapNgwee", () => {
  it("accepts positive integers only", () => {
    expect(pilotOrderCapNgwee(100_000)).toBe(100_000);
    expect(pilotOrderCapNgwee("100000")).toBe(100_000);
    expect(pilotOrderCapNgwee(0)).toBeNull();
    expect(pilotOrderCapNgwee(null)).toBeNull();
    expect(pilotOrderCapNgwee(undefined)).toBeNull();
  });
});

describe("exceedsPilotOrderCap", () => {
  const cap = 100_000;

  it("blocks above the cap and allows exactly at the cap", () => {
    expect(exceedsPilotOrderCap(100_001, cap)).toBe(true);
    expect(exceedsPilotOrderCap(100_000, cap)).toBe(false);
    expect(exceedsPilotOrderCap(99_999, cap)).toBe(false);
  });

  it("does not block when the cap is missing", () => {
    expect(exceedsPilotOrderCap(9_999_999, null)).toBe(false);
    expect(exceedsPilotOrderCap(9_999_999, undefined)).toBe(false);
  });
});

describe("fillPilotOrderLimitTemplate", () => {
  it("substitutes the formatted limit", () => {
    expect(fillPilotOrderLimitTemplate("Max {limit} during pilot.", "K1,000.00")).toBe(
      "Max K1,000.00 during pilot.",
    );
  });
});
