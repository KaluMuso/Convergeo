import { describe, expect, it } from "vitest";

import { suppliesRouteAllowed, type BusinessGate } from "./business-gate-policy";

describe("suppliesRouteAllowed", () => {
  it("returns false for guests and non-verified buyers", () => {
    expect(suppliesRouteAllowed({ accessToken: null, eligible: false })).toBe(false);
    expect(suppliesRouteAllowed({ accessToken: "tok", eligible: false })).toBe(false);
    expect(suppliesRouteAllowed({ accessToken: null, eligible: true })).toBe(false);
  });

  it("allows verified business buyers with a session", () => {
    expect(suppliesRouteAllowed({ accessToken: "tok", eligible: true })).toBe(true);
  });
});
