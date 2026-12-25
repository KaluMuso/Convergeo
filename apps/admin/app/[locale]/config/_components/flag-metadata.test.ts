import { describe, expect, it } from "vitest";

import { groupFlags, isMoneyAffectingFlag, MONEY_AFFECTING_FLAGS } from "./flag-metadata";

import type { FeatureFlag } from "./api";

function flag(name: string): FeatureFlag {
  return { flag: name, enabled: false };
}

describe("flag-metadata", () => {
  it("marks the money-affecting flags", () => {
    for (const name of MONEY_AFFECTING_FLAGS) {
      expect(isMoneyAffectingFlag(name)).toBe(true);
    }
    expect(isMoneyAffectingFlag("abandoned_cart")).toBe(false);
  });

  it("confirms pay_at_door and event_organiser_advance as money-affecting", () => {
    expect(isMoneyAffectingFlag("pay_at_door")).toBe(true);
    expect(isMoneyAffectingFlag("event_organiser_advance")).toBe(true);
  });

  it("keeps the event switches together and treats paid tickets as money-affecting", () => {
    expect(isMoneyAffectingFlag("event_paid_tickets_live")).toBe(true);
    const grouped = groupFlags([flag("event_approval_required"), flag("event_paid_tickets_live")]);
    expect(grouped.map((g) => g.key)).toEqual(["events"]);
  });

  it("groups known flags and buckets unknown flags under other", () => {
    const grouped = groupFlags([flag("coupons"), flag("public_launch"), flag("some_future_flag")]);
    expect(grouped.map((g) => g.key)).toEqual(["launch", "checkout", "other"]);
    expect(grouped.find((g) => g.key === "checkout")?.items.map((r) => r.flag)).toEqual([
      "coupons",
    ]);
    expect(grouped.find((g) => g.key === "other")?.items.map((r) => r.flag)).toEqual([
      "some_future_flag",
    ]);
  });
});
