// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import {
  eligibleVendorCouponListings,
  filterVendorCouponListings,
} from "./vendor-coupon-listing-picker";

describe("vendor coupon listing picker helpers", () => {
  const rows = [
    { id: "mine-a", title: "Solar lamp", status: "active" },
    { id: "mine-b", title: "Phone case", status: "paused" },
    { id: "mine-removed", title: "Old stock", status: "removed" },
  ];

  it("drops removed listings and matches titles for search", () => {
    const eligible = eligibleVendorCouponListings(rows);
    expect(eligible.map((row) => row.id)).toEqual(["mine-a", "mine-b"]);
    const filtered = filterVendorCouponListings(rows, "phone");
    expect(filtered.map((row) => row.id)).toEqual(["mine-b"]);
  });
});
