import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.example.test${path}`,
}));

import { fetchSupplies, fetchSupply } from "./supplies-api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("supplies api", () => {
  it("treats a 404 (flag off or hidden listing) as not_found", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 404 })));
    expect(await fetchSupplies(0)).toEqual({ kind: "not_found" });
    expect(await fetchSupply("x", null)).toEqual({ kind: "not_found" });
  });

  it("treats other failures and network errors as unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 503 })));
    expect(await fetchSupplies(0)).toEqual({ kind: "unavailable" });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    expect(await fetchSupply("x", "tok")).toEqual({ kind: "unavailable" });
  });

  it("sends the buyer token for the detail and never caches it", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify({ id: "a" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await fetchSupply("a/b", "tok");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api.example.test/supplies/a%2Fb");
    expect(init.cache).toBe("no-store");
    expect(init.headers).toEqual({ Authorization: "Bearer tok" });
  });
});
