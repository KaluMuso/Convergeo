import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

vi.mock("@vergeo/auth/browser-client", () => ({
  createBrowserClient: () => ({
    auth: {
      getSession: async () => ({
        data: { session: { access_token: "token" } },
      }),
    },
  }),
}));

import { isFollowingVendor, resetFollowCacheForTests, setVendorFollow } from "./engagement-api";

describe("isFollowingVendor", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    resetFollowCacheForTests();
  });

  it("requests follows within API max page size", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ items: [{ vendor_id: "v1" }] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    await isFollowingVendor("v1");

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/me/follows?limit=50",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("reads past the first 50 follows", async () => {
    const page1 = Array.from({ length: 50 }, (_, i) => ({ vendor_id: `a${i}` }));
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ items: page1 }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ items: [{ vendor_id: "late" }] }) });
    vi.stubGlobal("fetch", fetchMock);

    expect(await isFollowingVendor("late")).toBe(true);
    expect(fetchMock).toHaveBeenLastCalledWith(
      "https://api.example.test/me/follows?limit=50&offset=50",
      expect.objectContaining({ method: "GET" }),
    );
  });

  it("shares one read between buttons on the same page", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ items: [{ vendor_id: "v1" }] }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const a = await isFollowingVendor("v1");
    const b = await isFollowingVendor("v2");
    const c = await isFollowingVendor("v1");

    expect([a, b, c]).toEqual([true, false, true]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("returns null and tries again next time when the read fails", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ items: [{ vendor_id: "v1" }] }) });
    vi.stubGlobal("fetch", fetchMock);

    expect(await isFollowingVendor("v1")).toBeNull();
    expect(await isFollowingVendor("v1")).toBe(true);
  });

  it("keeps the shared list true after a follow", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ items: [] }) })
      .mockResolvedValueOnce({ ok: true, status: 204 });
    vi.stubGlobal("fetch", fetchMock);

    expect(await isFollowingVendor("v9")).toBe(false);
    expect(await setVendorFollow("v9", true)).toBe(true);
    expect(await isFollowingVendor("v9")).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
