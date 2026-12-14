import { describe, expect, it } from "vitest";

import { DEFAULT_PILOT_HIDE_CONFIG, parsePilotHideConfig } from "./pilot-hide-config";

describe("parsePilotHideConfig", () => {
  it("defaults fail-open when payload is invalid", () => {
    expect(parsePilotHideConfig(null)).toEqual(DEFAULT_PILOT_HIDE_CONFIG);
  });

  it("maps snake_case API fields", () => {
    expect(
      parsePilotHideConfig({
        wishlist: false,
        vendor_imports: true,
        business_buyers: false,
        vendor_collections: true,
        vendor_bulk_price: true,
        ads_flash_deals: false,
        ask_vergeo: true,
      }),
    ).toMatchObject({
      wishlist: false,
      vendorImports: true,
      businessBuyers: false,
      adsFlashDeals: false,
      askVergeo: true,
    });
  });

  it("treats explicit enabled true as on", () => {
    expect(parsePilotHideConfig({ wishlist: true, ask_vergeo: true }).wishlist).toBe(true);
    expect(parsePilotHideConfig({ wishlist: true, ask_vergeo: true }).askVergeo).toBe(true);
  });
});
