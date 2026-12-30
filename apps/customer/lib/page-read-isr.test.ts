import { afterEach, describe, expect, it, vi } from "vitest";

/**
 * ISR pages (revalidate + generateStaticParams) must not call unstable_noStore during
 * a read — even when the caller catches and shows an empty rail.
 */
vi.mock("next/cache", () => ({
  unstable_noStore: vi.fn(() => {
    throw new Error("unstable_noStore must not run during customer page reads");
  }),
}));

import { fetchJson } from "./fetch-json";
import { fetchRead } from "./fetch-read";

function connectError(code: string): TypeError {
  const error = new TypeError("fetch failed");
  (error as TypeError & { cause: unknown }).cause = Object.assign(new Error(`connect ${code}`), {
    code,
  });
  return error;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("page reads stay compatible with ISR (no unstable_noStore)", () => {
  it("fetchRead connection failure does not call unstable_noStore", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(connectError("ECONNRESET")));
    await expect(
      fetchRead("https://api.example.test/discovery/home", undefined, 0),
    ).rejects.toThrow("fetch failed");
  });

  it("fetchJson failure does not call unstable_noStore", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(connectError("ECONNRESET")));
    await expect(
      fetchJson("https://api.example.test/catalog/listings", { retryDelayMs: 0 }),
    ).rejects.toThrow("fetch failed");
  });
});
