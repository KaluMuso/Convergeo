import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { cookiesMock, createServerClientMock, absoluteApiUrlMock } = vi.hoisted(() => ({
  cookiesMock: vi.fn(),
  createServerClientMock: vi.fn(),
  absoluteApiUrlMock: vi.fn(),
}));

vi.mock("next/headers", () => ({
  cookies: cookiesMock,
}));

vi.mock("@vergeo/auth/server-client", () => ({
  createServerClient: createServerClientMock,
}));

vi.mock("./api-base-url", () => ({
  absoluteApiUrl: absoluteApiUrlMock,
}));

import { fetchShopsPilotDisplay } from "./shops-pilot-display";

function mockFeatureFlag(result: { data: { enabled: boolean } | null }) {
  const maybeSingle = vi.fn().mockResolvedValue(result);
  const eq = vi.fn().mockReturnValue({ maybeSingle });
  const select = vi.fn().mockReturnValue({ eq });
  const from = vi.fn().mockReturnValue({ select });
  createServerClientMock.mockReturnValue({ from });
  cookiesMock.mockResolvedValue({ getAll: () => [], set: () => undefined });
  return { from, maybeSingle };
}

describe("fetchShopsPilotDisplay", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    absoluteApiUrlMock.mockReturnValue("http://localhost:8000/public/config/storefront");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({}),
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("treats a missing feature_flags row as banner OFF", async () => {
    mockFeatureFlag({ data: null });
    const display = await fetchShopsPilotDisplay();
    expect(display.showPilotBanner).toBe(false);
  });

  it("shows the banner only when the flag row is enabled", async () => {
    mockFeatureFlag({ data: { enabled: true } });
    const display = await fetchShopsPilotDisplay();
    expect(display.showPilotBanner).toBe(true);
  });

  it("treats flag read errors as banner OFF", async () => {
    createServerClientMock.mockImplementation(() => {
      throw new Error("network");
    });
    cookiesMock.mockResolvedValue({ getAll: () => [], set: () => undefined });
    const display = await fetchShopsPilotDisplay();
    expect(display.showPilotBanner).toBe(false);
  });

  it("does not invent K amounts when public config omits them", async () => {
    mockFeatureFlag({ data: { enabled: false } });
    const display = await fetchShopsPilotDisplay();
    expect(display.codCapNgwee).toBeNull();
    expect(display.payoutThresholdNgwee).toBeNull();
  });
});
