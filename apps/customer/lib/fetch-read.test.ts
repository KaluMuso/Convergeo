import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchRead, isConnectionFailure } from "./fetch-read";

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
});

describe("fetchRead retries a loading page once", () => {
  it.each(["ETIMEDOUT", "ECONNRESET"])(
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
      const fetchMock = vi.fn().mockRejectedValue(connectError("ECONNRESET"));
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
