import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { unstable_noStore } from "next/cache";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchRead, hasUsedRetry, isConnectionFailure } from "./fetch-read";

vi.mock("next/cache", () => ({
  unstable_noStore: vi.fn(),
}));

function connectError(code: string): TypeError {
  const error = new TypeError("fetch failed");
  (error as TypeError & { cause: unknown }).cause = Object.assign(new Error(`connect ${code}`), {
    code,
  });
  return error;
}

const ok = () => new Response("{}", { status: 200 });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(unstable_noStore).mockClear();
});

describe("fetchRead retries a loading page once", () => {
  it.each(["ETIMEDOUT", "ECONNRESET", "UND_ERR_SOCKET"])(
    "retries a GET after %s and returns the second answer",
    async (code) => {
      const fetchMock = vi
        .fn()
        .mockRejectedValueOnce(connectError(code))
        .mockResolvedValueOnce(ok());
      vi.stubGlobal("fetch", fetchMock);
      const response = await fetchRead("https://api.example/x", undefined, 0);
      expect(response.status).toBe(200);
      expect(fetchMock).toHaveBeenCalledTimes(2);
    },
  );

  it("gives up after one retry when the other side closes both times", async () => {
    const fetchMock = vi.fn().mockRejectedValue(connectError("UND_ERR_SOCKET"));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchRead("https://api.example/x", undefined, 0)).rejects.toThrow("fetch failed");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("marks the error it throws after using its retry, and only then", async () => {
    const second = connectError("UND_ERR_HEADERS_TIMEOUT");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValueOnce(connectError("UND_ERR_SOCKET")).mockRejectedValueOnce(second),
    );
    await expect(fetchRead("https://api.example/x", undefined, 0)).rejects.toBe(second);
    expect(hasUsedRetry(second)).toBe(true);
    const unretried = connectError("UND_ERR_HEADERS_TIMEOUT");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(unretried));
    await expect(fetchRead("https://api.example/x", undefined, 0)).rejects.toBe(unretried);
    expect(hasUsedRetry(unretried)).toBe(false);
  });

  it("retries a HEAD request", async () => {
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(connectError("ETIMEDOUT"))
      .mockResolvedValueOnce(ok());
    vi.stubGlobal("fetch", fetchMock);
    await fetchRead("https://api.example/x", { method: "HEAD" }, 0);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("gives up after exactly one retry", async () => {
    const fetchMock = vi.fn().mockRejectedValue(connectError("ETIMEDOUT"));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchRead("https://api.example/x", undefined, 0)).rejects.toThrow("fetch failed");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("does not retry an HTTP error answer, including 5xx", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("no", { status: 503 }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await fetchRead("https://api.example/x", undefined, 0);
    expect(response.status).toBe(503);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("does not retry an abort, a timeout or an unrelated error", async () => {
    for (const error of [
      new DOMException("x", "AbortError"),
      new DOMException("x", "TimeoutError"),
      new Error("boom"),
    ]) {
      const fetchMock = vi.fn().mockRejectedValue(error);
      vi.stubGlobal("fetch", fetchMock);
      await expect(fetchRead("https://api.example/x", undefined, 0)).rejects.toBe(error);
      expect(fetchMock).toHaveBeenCalledTimes(1);
    }
  });

  it("does not retry when the caller already aborted", async () => {
    const controller = new AbortController();
    controller.abort();
    const fetchMock = vi.fn().mockRejectedValue(connectError("ETIMEDOUT"));
    vi.stubGlobal("fetch", fetchMock);
    await expect(
      fetchRead("https://api.example/x", { signal: controller.signal }, 0),
    ).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("recognises connection failures only", () => {
    expect(isConnectionFailure(connectError("ECONNRESET"))).toBe(true);
    expect(isConnectionFailure(new Error("fetch failed"))).toBe(false);
    // a bare undici "fetch failed" does not; a server-closed socket is retried by
    // fetchRead but is not a "could not connect" failure for the page loaders
    expect(isConnectionFailure(new TypeError("fetch failed"))).toBe(false);
    expect(isConnectionFailure(connectError("UND_ERR_SOCKET"))).toBe(false);
  });

  it("does not retry a bare fetch failed error", async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("fetch failed"));
    vi.stubGlobal("fetch", fetchMock);
    await expect(fetchRead("https://api.example/x", undefined, 0)).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("logs a recovered retry and does not opt out of caching on success", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(connectError("ECONNRESET"))
      .mockResolvedValueOnce(ok());
    vi.stubGlobal("fetch", fetchMock);
    await fetchRead("https://api.example.test/catalog/listings", undefined, 0);
    expect(logSpy).toHaveBeenCalledWith(
      "[customer page-read] route=/catalog/listings firstError=ECONNRESET recovered=true",
    );
    expect(unstable_noStore).not.toHaveBeenCalled();
    logSpy.mockRestore();
  });

  it("logs a failed retry, opts out of caching, and does not cache the route", async () => {
    const logSpy = vi.spyOn(console, "log").mockImplementation(() => {});
    const fetchMock = vi.fn().mockRejectedValue(connectError("ECONNRESET"));
    vi.stubGlobal("fetch", fetchMock);
    await expect(
      fetchRead("https://api.example.test/discovery/home", undefined, 0),
    ).rejects.toThrow("fetch failed");
    expect(logSpy).toHaveBeenCalledWith(
      "[customer page-read] route=/discovery/home firstError=ECONNRESET recovered=false",
    );
    expect(unstable_noStore).toHaveBeenCalledTimes(1);
    logSpy.mockRestore();
  });

  it("works under a Next-style per-render dedupe and keeps cache options", async () => {
    // Mirrors next/dist/server/lib/dedupe-fetch.js: an identical GET with no signal
    // and no keepalive returns the stored promise (even a rejected one), and Next
    // deletes `init.next` from the object it was given.
    const stored = new Map<string, Promise<Response>>();
    let network = 0;
    const origin = async (): Promise<Response> => {
      network += 1;
      if (network === 1) throw connectError("ECONNRESET");
      return ok();
    };
    const seenNext: unknown[] = [];
    const dedupe = (resource: string, options?: RequestInit & { next?: unknown }) => {
      seenNext.push(options?.next);
      const copy = options?.next;
      if (options) delete options.next;
      if (options?.signal || options?.keepalive) return origin();
      void copy;
      const key = resource;
      const hit = stored.get(key);
      if (hit) return hit;
      const pending = origin();
      stored.set(key, pending);
      return pending;
    };
    vi.stubGlobal("fetch", dedupe);
    const response = await fetchRead(
      "https://api.example/p",
      { next: { revalidate: 60, tags: ["p"] } } as RequestInit,
      0,
    );
    expect(response.status).toBe(200);
    expect(network).toBe(2);
    expect(seenNext).toEqual([
      { revalidate: 60, tags: ["p"] },
      { revalidate: 60, tags: ["p"] },
    ]);
  });
});

describe("fetchRead never sends a saving request twice", () => {
  const savingInits: Array<[string, RequestInit]> = [
    ["POST", { method: "POST", body: "{}" }],
    ["POST without body", { method: "POST" }],
    ["PUT", { method: "PUT", body: "{}" }],
    ["PATCH", { method: "patch", body: "{}" }],
    ["DELETE", { method: "DELETE" }],
    ["GET carrying a body", { method: "GET", body: "{}" }],
  ];

  it.each(savingInits)(
    "%s is attempted exactly once when the connection drops",
    async (_name, init) => {
      const fetchMock = vi.fn().mockRejectedValue(connectError("UND_ERR_SOCKET"));
      vi.stubGlobal("fetch", fetchMock);
      await expect(fetchRead("https://api.example/orders", init, 0)).rejects.toThrow(
        "fetch failed",
      );
      expect(fetchMock).toHaveBeenCalledTimes(1);
    },
  );

  it("a Request object with POST is attempted once", async () => {
    const fetchMock = vi.fn().mockRejectedValue(connectError("ETIMEDOUT"));
    vi.stubGlobal("fetch", fetchMock);
    const request = new Request("https://api.example/orders", { method: "POST", body: "{}" });
    await expect(fetchRead(request, undefined, 0)).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("no file that uses fetchRead sends a body or a saving method", () => {
    const root = join(__dirname, "..");
    const offenders: string[] = [];
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        if (name === "node_modules" || name === ".next") continue;
        const path = join(dir, name);
        if (statSync(path).isDirectory()) {
          walk(path);
        } else if (
          /\.(ts|tsx)$/.test(name) &&
          !/\.test\.tsx?$/.test(name) &&
          name !== "fetch-read.ts"
        ) {
          const source = readFileSync(path, "utf8");
          if (
            source.includes("fetch-read") &&
            /method:\s*["'`](POST|PUT|PATCH|DELETE)|\bbody:\s*(?![\s]|t\()/i.test(source)
          ) {
            offenders.push(path);
          }
        }
      }
    };
    walk(root);
    expect(offenders).toEqual([]);
  });
});
