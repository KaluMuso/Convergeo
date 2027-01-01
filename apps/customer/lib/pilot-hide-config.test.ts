import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./api-base-url", () => ({
  absoluteApiUrl: (path: string) => `http://api.test${path}`,
}));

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

describe("fetchPilotHideConfig failure handling (#1791)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  async function load() {
    vi.resetModules();
    return (await import("./pilot-hide-config")).fetchPilotHideConfig;
  }

  it("hides Ask (no dead /ask link) when the request throws, other flags stay fail-open", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("timeout")));
    const config = await (await load())();
    expect(config.askVergeo).toBe(false);
    expect(config).toEqual({ ...DEFAULT_PILOT_HIDE_CONFIG, askVergeo: false });
  });

  it("hides Ask when the endpoint answers non-2xx", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({}) }));
    expect((await (await load())()).askVergeo).toBe(false);
  });

  it("shows Ask when the endpoint says it is on", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ ask_vergeo: true }),
      }),
    );
    expect((await (await load())()).askVergeo).toBe(true);
  });
});

it("requires an explicit wishlist opt-in even on a failed config read", async () => {
  expect(parsePilotHideConfig({}).wishlist).toBe(false);
  expect((await import("./pilot-hide-config")).FAILED_FETCH_PILOT_HIDE_CONFIG.wishlist).toBe(false);
});
