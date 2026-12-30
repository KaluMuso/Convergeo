import { describe, expect, it } from "vitest";

import { isPartnerADemoEnabled } from "../../../lib/partner-a-demo";
import { filterVendorNavGroups } from "../_components/vendor-nav-config";

function allCaps(partner: boolean) {
  return {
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
    enquiries: true,
    profile: true,
    payouts: true,
    disputes: true,
    intake: true,
    settings: true,
    offers: true,
    coupons: true,
    extras: true,
    partner,
  };
}

describe("Partner A nav", () => {
  it("hides Partner A when the demo switch is off", () => {
    const keys = filterVendorNavGroups(allCaps(false)).flatMap((g) => g.items.map((i) => i.key));
    expect(keys).not.toContain("partner");
  });

  it("shows Partner A when the demo switch is on", () => {
    const keys = filterVendorNavGroups(allCaps(true)).flatMap((g) => g.items.map((i) => i.key));
    expect(keys).toContain("partner");
  });

  it("matches env helper default", () => {
    expect(isPartnerADemoEnabled()).toBe(false);
  });
});
