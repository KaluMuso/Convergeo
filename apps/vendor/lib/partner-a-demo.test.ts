import { describe, expect, it } from "vitest";

import { isPartnerADemoEnabled } from "./partner-a-demo";

describe("isPartnerADemoEnabled", () => {
  it("is off unless explicitly enabled", () => {
    expect(isPartnerADemoEnabled(undefined)).toBe(false);
    expect(isPartnerADemoEnabled("")).toBe(false);
    expect(isPartnerADemoEnabled("false")).toBe(false);
    expect(isPartnerADemoEnabled("0")).toBe(false);
  });

  it("accepts true and 1", () => {
    expect(isPartnerADemoEnabled("true")).toBe(true);
    expect(isPartnerADemoEnabled("TRUE")).toBe(true);
    expect(isPartnerADemoEnabled("1")).toBe(true);
  });
});
