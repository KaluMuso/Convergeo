import { afterEach, describe, expect, it } from "vitest";

import { isComingSoon } from "./pilot-verticals";

describe("isComingSoon", () => {
  afterEach(() => {
    delete process.env.NEXT_PUBLIC_PILOT_SERVICES_COMING_SOON;
    delete process.env.NEXT_PUBLIC_PILOT_EVENTS_COMING_SOON;
  });

  it("defaults to true for the pilot", () => {
    expect(isComingSoon("services")).toBe(true);
    expect(isComingSoon("events")).toBe(true);
  });

  it("respects env overrides", () => {
    process.env.NEXT_PUBLIC_PILOT_SERVICES_COMING_SOON = "false";
    process.env.NEXT_PUBLIC_PILOT_EVENTS_COMING_SOON = "0";
    expect(isComingSoon("services")).toBe(false);
    expect(isComingSoon("events")).toBe(false);
  });
});
