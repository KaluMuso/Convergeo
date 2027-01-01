import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getStorefrontAvailability } from "./storefront-availability";
import {
  EMPTY_STOREFRONT_CONFIG,
  fetchStorefrontConfig,
  fetchStorefrontConfigClient,
  parseStorefrontConfig,
  resetStorefrontConfigCacheForTests,
} from "./storefront-config";

describe("parseStorefrontConfig", () => {
  it("accepts valid integers", () => {
    expect(
      parseStorefrontConfig({ free_delivery_threshold_ngwee: 35_000, low_stock_threshold: 3 }),
    ).toEqual({
      freeDeliveryThresholdNgwee: 35_000,
      lowStockThreshold: 3,
      coupons: false,
      giftOrders: false,
      birthdays: false,
      servicesLive: false,
      eventsLive: false,
      pilotMaxOrderNgwee: null,
      productQuestionsEnabled: false,
    });
  });

  it("reads the pilot per-checkout cap when set", () => {
    expect(parseStorefrontConfig({ pilot_max_order_ngwee: 100_000 }).pilotMaxOrderNgwee).toBe(
      100_000,
    );
    expect(parseStorefrontConfig({ pilot_max_order_ngwee: 0 }).pilotMaxOrderNgwee).toBeNull();
  });

  it("reads growth flags only when explicitly true", () => {
    const config = parseStorefrontConfig({
      coupons_enabled: true,
      gift_orders_enabled: "true",
      birthday_greetings_enabled: true,
    });
    expect(config.coupons).toBe(true);
    expect(config.giftOrders).toBe(false);
    expect(config.birthdays).toBe(true);
  });

  it("enables product questions only when product_questions_enabled is true", () => {
    expect(parseStorefrontConfig({}).productQuestionsEnabled).toBe(false);
    expect(parseStorefrontConfig({ product_questions_enabled: true }).productQuestionsEnabled).toBe(
      true,
    );
  });

  it("keeps services and events coming soon unless the flags are explicitly true", () => {
    expect(parseStorefrontConfig({}).servicesLive).toBe(false);
    expect(parseStorefrontConfig({ services_live: "true", events_live: 1 })).toMatchObject({
      servicesLive: false,
      eventsLive: false,
    });
    expect(parseStorefrontConfig({ services_live: true, events_live: true })).toMatchObject({
      servicesLive: true,
      eventsLive: true,
    });
  });

  it("nulls missing, float, negative and zero-threshold values", () => {
    expect(parseStorefrontConfig({})).toEqual(EMPTY_STOREFRONT_CONFIG);
    expect(parseStorefrontConfig(null)).toEqual(EMPTY_STOREFRONT_CONFIG);
    expect(
      parseStorefrontConfig({ free_delivery_threshold_ngwee: 12.5, low_stock_threshold: -1 }),
    ).toEqual(EMPTY_STOREFRONT_CONFIG);
    expect(
      parseStorefrontConfig({ free_delivery_threshold_ngwee: 0 }).freeDeliveryThresholdNgwee,
    ).toBeNull();
  });
});

describe("storefront config fetch", () => {
  beforeEach(() => {
    resetStorefrontConfigCacheForTests();
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "development");
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://localhost:8000");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it.each([true, false])("preserves explicit page flags (%s) for route checks", async (live) => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ services_live: live, events_live: live })),
    );
    expect(await getStorefrontAvailability({ throwOnFailure: true })).toEqual({
      services: live,
      events: live,
    });
  });

  it("keeps a temporary config error distinct from disabled page flags", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 503 })),
    );
    await expect(getStorefrontAvailability({ throwOnFailure: true })).rejects.toThrow(
      "Storefront configuration unavailable",
    );
    expect(await getStorefrontAvailability()).toEqual({ services: false, events: false });
  });

  it("returns empty config when the API fails (server)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    expect(await fetchStorefrontConfig()).toEqual(EMPTY_STOREFRONT_CONFIG);
  });

  it("returns empty config on a non-OK response (client) and retries next time", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ free_delivery_threshold_ngwee: 20_000, low_stock_threshold: 5 }),
      });
    vi.stubGlobal("fetch", fetchMock);
    expect(await fetchStorefrontConfigClient()).toEqual(EMPTY_STOREFRONT_CONFIG);
    expect((await fetchStorefrontConfigClient()).freeDeliveryThresholdNgwee).toBe(20_000);
    expect(fetchMock.mock.calls[0]![0]).toBe("http://localhost:8000/public/config/storefront");
  });
});
