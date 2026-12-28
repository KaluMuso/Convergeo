import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
  getApiBaseUrl: () => "https://api.test",
}));

import { fetchVendorProfile, VendorRateLimitedError } from "./fetch-vendor";

afterEach(() => vi.unstubAllGlobals());

describe("fetchVendorProfile", () => {
  it("turns the API 301 for a renamed shop into a redirect result", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(
        new Response(null, { status: 301, headers: { location: "/directory/vergeo-gadgets" } }),
      );
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchVendorProfile("vergeo-tech")).resolves.toEqual({
      kind: "redirect",
      slug: "vergeo-gadgets",
    });
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({ redirect: "manual" });
  });

  it("uses no-store when revalidate is false", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ vendor: {} }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await fetchVendorProfile("vergeo-tech", { revalidate: false });
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({ cache: "no-store" });
  });

  it("treats a redirect to itself as not found", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(null, { status: 301, headers: { location: "/directory/vergeo-tech" } }),
        ),
    );
    await expect(fetchVendorProfile("vergeo-tech")).resolves.toEqual({ kind: "not_found" });
  });

  it("throws on a 429 instead of returning a page-able result, without a second API call", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 429 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchVendorProfile("vergeo-tech")).rejects.toBeInstanceOf(VendorRateLimitedError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("still reports other API errors as unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 503 })));
    await expect(fetchVendorProfile("vergeo-tech")).resolves.toEqual({ kind: "unavailable" });
  });

  it("treats API 404 as not_found for an unknown shop", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 404 })));
    await expect(fetchVendorProfile("nope")).resolves.toEqual({ kind: "not_found" });
  });
});
