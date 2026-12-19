import { describe, expect, it } from "vitest";

import {
  VENDOR_NAV_GROUPS,
  filterVendorNavGroups,
} from "../app/[locale]/_components/vendor-nav-config";

import {
  applyVendorTypeNavOrdering,
  buildVendorMobilePrimaryForType,
  MOBILE_PRIMARY_BY_TYPE,
} from "./vendor-type-nav";

describe("vendor-type-nav", () => {
  const allOn = filterVendorNavGroups(
    {
      home: true,
      orders: true,
      listings: true,
      source: true,
      scan: true,
      returns: true,
      analytics: true,
      services: true,
      events: true,
      rfq: true,
      jobs: true,
      clips: true,
      reviews: true,
      questions: true,
      profile: true,
      payouts: true,
      disputes: true,
      intake: true,
      settings: true,
      offers: true,
      coupons: true,
      extras: true,
    },
    VENDOR_NAV_GROUPS,
  );

  it("uses wholesaler mobile tabs when type is wholesaler", () => {
    expect(MOBILE_PRIMARY_BY_TYPE.wholesaler).toEqual(["home", "listings", "source"]);
    const primary = buildVendorMobilePrimaryForType(allOn, "wholesaler");
    expect(primary.slice(0, 3)).toEqual(["home", "listings", "source"]);
  });

  it("puts source before listings in the operate group for wholesalers", () => {
    const ordered = applyVendorTypeNavOrdering(allOn, "wholesaler");
    const operate = ordered.find((g) => g.key === "operate");
    expect(operate?.items.map((i) => i.key).slice(0, 3)).toEqual(["home", "source", "listings"]);
  });
});
