import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
  getApiBaseUrl: () => "https://api.test",
}));

import { lookupVendorTrust } from "./lookup-vendor-trust";

afterEach(() => vi.unstubAllGlobals());

describe("lookupVendorTrust", () => {
  it("reports unavailable, not an error, when the directory API rate limits the lookup", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(null, { status: 429 })),
    );
    await expect(lookupVendorTrust("vergeo-tech")).resolves.toEqual({
      kind: "unavailable",
    });
  });

  it("lets other errors through", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(null, { status: 404 })),
    );
    await expect(lookupVendorTrust("vergeo-tech")).resolves.toEqual({
      kind: "not_found",
    });
  });
});
