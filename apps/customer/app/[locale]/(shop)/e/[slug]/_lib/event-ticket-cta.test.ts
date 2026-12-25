import { describe, expect, it } from "vitest";

import { shouldShowEventStickyTicketCta } from "./event-ticket-cta";

const future = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString();
const past = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000).toISOString();

describe("shouldShowEventStickyTicketCta", () => {
  it("is false without ticket types", () => {
    expect(shouldShowEventStickyTicketCta(0, false, [{ starts_at: future }])).toBe(false);
  });

  it("is false when sold out", () => {
    expect(shouldShowEventStickyTicketCta(2, true, [{ starts_at: future }])).toBe(false);
  });

  it("is false when every instance is in the past", () => {
    expect(shouldShowEventStickyTicketCta(1, false, [{ starts_at: past }])).toBe(false);
  });

  it("is true when types exist and an instance is upcoming", () => {
    expect(
      shouldShowEventStickyTicketCta(1, false, [{ starts_at: past }, { starts_at: future }]),
    ).toBe(true);
  });
});
