import { describe, expect, it } from "vitest";

import { isVendorPayoutsEnabled } from "../../../../lib/payouts-availability";

describe("isVendorPayoutsEnabled", () => {
  it("fails closed unless explicitly true", () => {
    expect(isVendorPayoutsEnabled(undefined)).toBe(false);
    expect(isVendorPayoutsEnabled("")).toBe(false);
    expect(isVendorPayoutsEnabled("false")).toBe(false);
    expect(isVendorPayoutsEnabled("yes")).toBe(false);
    expect(isVendorPayoutsEnabled("true")).toBe(true);
    expect(isVendorPayoutsEnabled(" 1 ")).toBe(true);
  });
});
