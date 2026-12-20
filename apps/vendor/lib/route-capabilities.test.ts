import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  flagRows: [] as Array<{ flag: string; enabled: boolean }>,
  flagError: null as unknown,
  flagQueries: 0,
  user: { id: "user-1" } as { id: string } | null,
  vendorId: "vendor-1" as string | null,
  archetype: null as string | null,
  vendorHangs: false,
  vendorLookupColumn: null as string | null,
  vendorLookupUserId: null as string | null,
  vendorLookupThrows: false,
  allowlist: JSON.stringify(["vendor-1"]) as unknown,
}));

vi.mock("next/headers", () => ({ cookies: async () => ({}) }));
vi.mock("@vergeo/auth/server-client", () => ({
  createServerClient: () => ({
    auth: { getUser: async () => ({ data: { user: mocks.user } }) },
    from: (table: string) => {
      if (table === "feature_flags") {
        return {
          select: () => ({
            in: async () => {
              mocks.flagQueries += 1;
              return mocks.flagError
                ? { data: null, error: mocks.flagError }
                : { data: mocks.flagRows, error: null };
            },
          }),
        };
      }
      if (table === "vendors") {
        return {
          select: () => ({
            eq: (column: string, userId: string) => {
              mocks.vendorLookupColumn = column;
              mocks.vendorLookupUserId = userId;
              return {
                maybeSingle: async () => {
                  if (mocks.vendorHangs) {
                    return new Promise(() => {});
                  }
                  if (mocks.vendorLookupThrows) {
                    throw new Error("vendor lookup failed");
                  }
                  return {
                    data: mocks.vendorId
                      ? {
                          id: mocks.vendorId,
                          business_archetype: mocks.archetype,
                        }
                      : null,
                  };
                },
              };
            },
          }),
        };
      }
      return {
        select: () => ({
          eq: () => ({
            maybeSingle: async () => ({ data: { value: mocks.allowlist } }),
          }),
        }),
      };
    },
  }),
}));

import {
  FLAG_CACHE_TTL_MS,
  isBundlesRouteAccessible,
  isClipsRouteAccessible,
  isCouponsRouteAccessible,
  isIntakeRouteAccessible,
  isShopStickerRouteAccessible,
  resetCapabilityFlagCache,
  resolveVendorBusinessType,
  BUSINESS_TYPE_BUDGET_MS,
} from "./route-capabilities";

beforeEach(() => {
  vi.useRealTimers();
  resetCapabilityFlagCache();
  mocks.flagQueries = 0;
  mocks.flagError = null;
  mocks.flagRows = [
    { flag: "clips", enabled: true },
    { flag: "bundles", enabled: false },
    { flag: "coupons", enabled: true },
    { flag: "waha_vendor_intake", enabled: true },
  ];
  mocks.user = { id: "user-1" };
  mocks.vendorId = "vendor-1";
  mocks.archetype = null;
  mocks.vendorHangs = false;
  mocks.vendorLookupColumn = null;
  mocks.vendorLookupUserId = null;
  mocks.vendorLookupThrows = false;
  mocks.allowlist = JSON.stringify(["vendor-1"]);
});

describe("route capability flags", () => {
  it("answers all four flags from one batched query", async () => {
    const results = await Promise.all([
      isClipsRouteAccessible(),
      isBundlesRouteAccessible(),
      isCouponsRouteAccessible(),
      isIntakeRouteAccessible(),
    ]);
    expect(results).toEqual([true, false, true, true]);
    expect(mocks.flagQueries).toBe(1);
  });

  it("reuses the result across requests until the TTL elapses", async () => {
    vi.useFakeTimers();
    await isClipsRouteAccessible();
    await isCouponsRouteAccessible();
    expect(mocks.flagQueries).toBe(1);
    mocks.flagRows = [{ flag: "clips", enabled: false }];
    vi.advanceTimersByTime(FLAG_CACHE_TTL_MS + 1);
    expect(await isClipsRouteAccessible()).toBe(false);
    expect(mocks.flagQueries).toBe(2);
  });

  it("treats a missing flag row as off", async () => {
    mocks.flagRows = [];
    expect(await isClipsRouteAccessible()).toBe(false);
  });

  it("fails closed on a query error and does not cache the failure", async () => {
    mocks.flagError = new Error("boom");
    expect(await isClipsRouteAccessible()).toBe(false);
    mocks.flagError = null;
    expect(await isClipsRouteAccessible()).toBe(true);
    expect(mocks.flagQueries).toBe(2);
  });
});

describe("resolveVendorIdForUser (via intake route)", () => {
  beforeEach(() => {
    mocks.flagRows = [{ flag: "waha_vendor_intake", enabled: true }];
    resetCapabilityFlagCache();
  });

  it("queries vendors by owner_user_id for the signed-in user", async () => {
    await isIntakeRouteAccessible();
    expect(mocks.vendorLookupColumn).toBe("owner_user_id");
    expect(mocks.vendorLookupUserId).toBe("user-1");
  });

  it("opens intake when the vendor is on the allowlist", async () => {
    expect(await isIntakeRouteAccessible()).toBe(true);
  });

  it("closes intake when the vendor is not on the allowlist", async () => {
    mocks.vendorId = "vendor-not-listed";
    expect(await isIntakeRouteAccessible()).toBe(false);
  });

  it("closes intake when the vendor row is missing", async () => {
    mocks.vendorId = null;
    expect(await isIntakeRouteAccessible()).toBe(false);
  });

  it("fails closed when the vendor lookup throws", async () => {
    mocks.vendorLookupThrows = true;
    expect(await isIntakeRouteAccessible()).toBe(false);
  });
});

describe("intake access", () => {
  it("stays per-vendor even though the flag is cached", async () => {
    expect(await isIntakeRouteAccessible()).toBe(true);
    mocks.vendorId = "vendor-2";
    expect(await isIntakeRouteAccessible()).toBe(false);
    expect(mocks.flagQueries).toBe(1);
  });

  it("is closed when the flag is off, the vendor is unknown or the allowlist is empty", async () => {
    mocks.flagRows = [{ flag: "waha_vendor_intake", enabled: false }];
    expect(await isIntakeRouteAccessible()).toBe(false);

    resetCapabilityFlagCache();
    mocks.flagRows = [{ flag: "waha_vendor_intake", enabled: true }];
    mocks.vendorId = null;
    expect(await isIntakeRouteAccessible()).toBe(false);

    mocks.vendorId = "vendor-1";
    mocks.allowlist = "[]";
    expect(await isIntakeRouteAccessible()).toBe(false);
  });
});

describe("vendor type views flag (vendor_type_views)", () => {
  it("is off when the flag row is missing or disabled", async () => {
    const { isVendorTypeViewsEnabled } = await import("./route-capabilities");
    mocks.flagRows = [{ flag: "clips", enabled: true }];
    expect(await isVendorTypeViewsEnabled()).toBe(false);

    mocks.flagRows = [{ flag: "vendor_type_views", enabled: false }];
    expect(await isVendorTypeViewsEnabled()).toBe(false);
  });

  it("is on when enabled", async () => {
    const { isVendorTypeViewsEnabled } = await import("./route-capabilities");
    mocks.flagRows = [{ flag: "vendor_type_views", enabled: true }];
    expect(await isVendorTypeViewsEnabled()).toBe(true);
  });
});

describe("shop sticker flag (shop_sticker_qr)", () => {
  it("is off when the flag row does not exist", async () => {
    mocks.flagRows = [{ flag: "clips", enabled: true }];
    expect(await isShopStickerRouteAccessible()).toBe(false);
  });

  it("is off when the row exists but is disabled", async () => {
    mocks.flagRows = [{ flag: "shop_sticker_qr", enabled: false }];
    expect(await isShopStickerRouteAccessible()).toBe(false);
  });

  it("is on only when the row is enabled", async () => {
    mocks.flagRows = [{ flag: "shop_sticker_qr", enabled: true }];
    expect(await isShopStickerRouteAccessible()).toBe(true);
  });

  it("fails closed on a query error", async () => {
    mocks.flagRows = [{ flag: "shop_sticker_qr", enabled: true }];
    mocks.flagError = new Error("boom");
    expect(await isShopStickerRouteAccessible()).toBe(false);
  });
});

describe("resolveVendorBusinessType", () => {
  it("is null while the vendor_business_types flag is OFF, even with an archetype set", async () => {
    mocks.archetype = "importer_wholesaler";
    expect(await resolveVendorBusinessType()).toBeNull();
  });

  it("maps the signed-in vendor's archetype once the flag is ON", async () => {
    mocks.flagRows = [{ flag: "vendor_business_types", enabled: true }];
    mocks.archetype = "importer_wholesaler";
    expect(await resolveVendorBusinessType()).toBe("wholesaler");
    expect(mocks.vendorLookupColumn).toBe("owner_user_id");
    expect(mocks.vendorLookupUserId).toBe("user-1");
  });

  it("is null when nobody is signed in, there is no archetype, or the lookup fails", async () => {
    mocks.flagRows = [{ flag: "vendor_business_types", enabled: true }];
    mocks.archetype = "market_trader";
    mocks.user = null;
    expect(await resolveVendorBusinessType()).toBeNull();

    mocks.user = { id: "user-1" };
    mocks.archetype = null;
    expect(await resolveVendorBusinessType()).toBeNull();

    mocks.archetype = "market_trader";
    mocks.vendorLookupThrows = true;
    expect(await resolveVendorBusinessType()).toBeNull();
  });
});

describe("resolveVendorBusinessType budget", () => {
  it("returns null instead of holding the layout when Supabase is slow", async () => {
    vi.useFakeTimers();
    mocks.flagRows = [{ flag: "vendor_business_types", enabled: true }];
    mocks.archetype = "market_trader";
    mocks.vendorHangs = true;
    const pending = resolveVendorBusinessType();
    await vi.advanceTimersByTimeAsync(BUSINESS_TYPE_BUDGET_MS);
    expect(await pending).toBeNull();
    vi.useRealTimers();
  });
});
