import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.example.test${path}`,
}));

const getSession = vi.fn();
vi.mock("@vergeo/auth/browser-client", () => ({
  createBrowserClient: () => ({ auth: { getSession } }),
}));

import { fetchPickupLocations } from "./pickup-locations";

const ok = () =>
  new Response(JSON.stringify({ branch_tracked: false, locations: [] }), { status: 200 });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("fetchPickupLocations", () => {
  it("sends the signed-in buyer's token so a wholesale listing resolves", async () => {
    getSession.mockResolvedValue({ data: { session: { access_token: "tok" } } });
    const fetchMock = vi.fn().mockResolvedValue(ok());
    vi.stubGlobal("fetch", fetchMock);
    await fetchPickupLocations("a/b");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://api.example.test/products/listings/a%2Fb/pickup-locations");
    expect(init.headers).toEqual({ Authorization: "Bearer tok" });
  });

  it("sends no Authorization header when signed out", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    const fetchMock = vi.fn().mockResolvedValue(ok());
    vi.stubGlobal("fetch", fetchMock);
    await fetchPickupLocations("x");
    expect((fetchMock.mock.calls[0] as [string, RequestInit])[1].headers).toBeUndefined();
  });
});
