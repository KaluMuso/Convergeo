import { afterEach, describe, expect, it, vi } from "vitest";

import { readStorefrontFlag } from "./api-route-probe";

const env = {
  NEXT_PUBLIC_API_BASE_URL: "https://api.example.test",
  NEXT_PUBLIC_DEPLOYMENT_PLANE: "production",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

function stubFetch(make: () => Response | Error) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      const response = make();
      if (response instanceof Error) {
        throw response;
      }
      return response;
    }),
  );
}

describe("readStorefrontFlag", () => {
  it("is true only when the flag is exactly true", async () => {
    stubFetch(() => new Response(JSON.stringify({ services_live: true, events_live: false })));
    expect(await readStorefrontFlag("services_live", env)).toBe(true);
    expect(await readStorefrontFlag("events_live", env)).toBe(false);
  });

  it("fails closed on API errors and network failures", async () => {
    stubFetch(() => new Response("{}", { status: 503 }));
    expect(await readStorefrontFlag("services_live", env)).toBe(false);
    stubFetch(() => new Error("down"));
    expect(await readStorefrontFlag("services_live", env)).toBe(false);
  });
});
