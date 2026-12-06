import { describe, expect, it } from "vitest";

import { groupFlags, isMoneyAffectingFlag, MONEY_AFFECTING_FLAGS } from "./flag-metadata";

import type { FeatureFlag } from "./api";

function flag(name: string): FeatureFlag {
  return { flag: name, enabled: false };
}

describe("flag-metadata", () => {
  it("marks the four money-affecting flags", () => {
    for (const name of MONEY_AFFECTING_FLAGS) {
      expect(isMoneyAffectingFlag(name)).toBe(true);
    }
    expect(isMoneyAffectingFlag("abandoned_cart")).toBe(false);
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
