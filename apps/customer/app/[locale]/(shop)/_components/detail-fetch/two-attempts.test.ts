import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
  getApiBaseUrl: () => "https://api.test",
}));

import { fetchProduct } from "../pdp/fetch-product";

import { fetchEventDetail } from "./fetch-event";
import { fetchServiceDetail } from "./fetch-service";
import { fetchVendorProfile } from "./fetch-vendor";

function connectError(): TypeError {
  const error = new TypeError("fetch failed");
  (error as TypeError & { cause: unknown }).cause = Object.assign(new Error("connect ETIMEDOUT"), {
    code: "ETIMEDOUT",
  });
  return error;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("detail reads stop at two attempts when the connection fails", () => {
  const cases: Array<[string, () => Promise<unknown>]> = [
    ["product", () => fetchProduct("a-product")],
    ["vendor", () => fetchVendorProfile("a-vendor")],
    ["event", () => fetchEventDetail("an-event")],
    ["service", () => fetchServiceDetail("a-service")],
  ];

  it.each(cases)("%s: 2 requests in total, then unavailable", async (_name, run) => {
    const fetchMock = vi.fn().mockRejectedValue(connectError());
    vi.stubGlobal("fetch", fetchMock);
    const result = await run();
    expect(result).toEqual({ kind: "unavailable" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it.each(cases)("%s: a first failure then success still works", async (_name, run) => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(connectError())
      .mockResolvedValue(new Response(JSON.stringify({ id: "x" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const result = (await run()) as { kind: string };
    expect(result.kind).not.toBe("unavailable");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
