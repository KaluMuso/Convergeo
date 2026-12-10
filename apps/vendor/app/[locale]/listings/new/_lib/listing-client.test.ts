import { afterEach, describe, expect, it, vi } from "vitest";

import { createListingClient } from "./listing-client";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("listing client catalog search", () => {
  it("uses the vendor catalogue lookup, which also finds products with no live offer", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          query: "chair",
          suggestions: [
            { entity_kind: "product", entity_id: "p1", label: "Office chair" },
            { entity_kind: "vendor", entity_id: "v1", label: "Chair shop" },
          ],
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await createListingClient(() => "token").suggestProducts("chair");

    const url = new URL(String(fetchMock.mock.calls[0]?.[0]), "http://localhost");
    expect(url.pathname).toBe("/vendor/listings/canonical-search");
    expect(url.searchParams.get("q")).toBe("chair");
    expect(result.map((item) => item.entity_id)).toEqual(["p1"]);
  });
});
