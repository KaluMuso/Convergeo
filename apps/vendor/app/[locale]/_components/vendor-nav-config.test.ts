import { describe, expect, it } from "vitest";

import { BUSINESS_TYPES } from "../_lib/business-type";

import {
  applyBusinessTypeNavPriority,
  flattenVendorNavItems,
  VENDOR_NAV_GROUPS,
} from "./vendor-nav-config";

const keysOf = (groups: typeof VENDOR_NAV_GROUPS) =>
  flattenVendorNavItems(groups)
    .map((item) => item.key)
    .sort();

describe("applyBusinessTypeNavPriority", () => {
  it("returns the groups unchanged when there is no business type (flag off)", () => {
    expect(applyBusinessTypeNavPriority(VENDOR_NAV_GROUPS, null)).toBe(VENDOR_NAV_GROUPS);
  });

  it("never adds or removes a screen for any type", () => {
    for (const type of BUSINESS_TYPES) {
      const result = applyBusinessTypeNavPriority(VENDOR_NAV_GROUPS, type);
      expect(keysOf(result)).toEqual(keysOf(VENDOR_NAV_GROUPS));
      expect(result.map((group) => group.key)).toEqual(VENDOR_NAV_GROUPS.map((group) => group.key));
    }
  });

  it("moves a service provider's work screens to the front of Sell", () => {
    const sell = applyBusinessTypeNavPriority(VENDOR_NAV_GROUPS, "service_provider").find(
      (group) => group.key === "sell",
    );
    expect(sell?.items.slice(0, 3).map((item) => item.key)).toEqual(["services", "rfq", "jobs"]);
  });

  it("keeps the order of everything not named in the priority list", () => {
    const base = VENDOR_NAV_GROUPS.find((group) => group.key === "sell")!.items.map(
      (item) => item.key,
    );
    const sell = applyBusinessTypeNavPriority(VENDOR_NAV_GROUPS, "transporter").find(
      (group) => group.key === "sell",
    )!;
    const rest = sell.items.map((item) => item.key).filter((key) => key !== "jobs");
    expect(rest).toEqual(base.filter((key) => key !== "jobs"));
    expect(sell.items[0]?.key).toBe("jobs");
  });
});
