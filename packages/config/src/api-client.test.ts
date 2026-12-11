import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  DEFAULT_API_CLIENT_TIMEOUT_MS,
  createApiClient,
  setApiDefaultHeaders,
} from "./api-client";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

beforeEach(() => {
  vi.useRealTimers();
});

describe("createApiClient", () => {
  it("returns typed data on success", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ status: "ok" }),
      }),
    );

    const client = createApiClient({ baseUrl: "https://api.example.com" });
    const data = await client.request<{ status: string }>("/healthz");

    expect(data).toEqual({ status: "ok" });
  });

  it("throws ApiError with envelope code and request id", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 422,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          error: {
            code: "validation_error",
            message: "Request validation failed",
            details: { field: "email" },
            request_id: "req-123",
          },
        }),
      }),
    );

    const client = createApiClient({ baseUrl: "https://api.example.com" });

    await expect(client.request("/orders")).rejects.toMatchObject({
      code: "validation_error",
      requestId: "req-123",
      status: 422,
    });
  });

  it("throws network_error on fetch failure", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));

    const client = createApiClient({ baseUrl: "https://api.example.com" });

    await expect(client.request("/healthz")).rejects.toBeInstanceOf(ApiError);
    await expect(client.request("/healthz")).rejects.toMatchObject({
      code: "network_error",
    });
  });

  it("injects Authorization when getToken returns a token", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ ok: true }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const client = createApiClient({
      baseUrl: "https://api.example.com",
      getToken: () => "secret-token",
    });

    await client.request("/me");

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer secret-token");
  });

  it("adds registered default headers without overriding explicit ones", async () => {
    const fetchMock = vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    setApiDefaultHeaders(() => ({ "X-Vendor-Branch": "branch-1" }));
    try {
      const client = createApiClient({ baseUrl: "https://api.test" });
      await client.request("/a");
      await client.request("/b", { headers: { "X-Vendor-Branch": "explicit" } });
      const first = new Headers(fetchMock.mock.calls[0]?.[1]?.headers as HeadersInit);
      const second = new Headers(fetchMock.mock.calls[1]?.[1]?.headers as HeadersInit);
      expect(first.get("X-Vendor-Branch")).toBe("branch-1");
      expect(second.get("X-Vendor-Branch")).toBe("explicit");
      setApiDefaultHeaders(() => null);
      await client.request("/c");
      const third = new Headers(fetchMock.mock.calls[2]?.[1]?.headers as HeadersInit);
      expect(third.has("X-Vendor-Branch")).toBe(false);
    } finally {
      setApiDefaultHeaders(null);
    }
  });
});

describe("timeout and retry", () => {
  it("aborts a hung request within the timeout budget", async () => {
    vi.useFakeTimers();
    const timeoutMs = 1_000;
    const fetchMock = vi.fn().mockImplementation((_url: string, init?: RequestInit) => {
      return new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(init.signal!.reason));
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const client = createApiClient({
      baseUrl: "https://api.example.com",
      timeoutMs,
      getRetries: 0,
    });
    const pending = client.request("/healthz");
    pending.catch(() => {});
    await vi.advanceTimersByTimeAsync(timeoutMs);
    await expect(pending).rejects.toMatchObject({
      code: "request_timeout",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(timeoutMs).toBeLessThan(DEFAULT_API_CLIENT_TIMEOUT_MS);
  });

  it("retries idempotent GET on 5xx but not POST", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          error: {
            code: "unavailable",
            message: "down",
            request_id: "r1",
          },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({ ok: true }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 503,
        headers: new Headers({ "content-type": "application/json" }),
        json: async () => ({
          error: {
            code: "unavailable",
            message: "down",
            request_id: "r2",
          },
        }),
      });
    vi.stubGlobal("fetch", fetchMock);

    const client = createApiClient({
      baseUrl: "https://api.example.com",
      getRetries: 1,
      retryDelayMs: 0,
    });

    await expect(client.request("/a", { method: "GET" })).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await expect(client.request("/b", { method: "POST", body: "{}" })).rejects.toMatchObject({
      code: "unavailable",
    });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});

describe("204 No Content", () => {
  it("resolves to null instead of throwing on an empty JSON-typed 204", async () => {
    const { createApiClient } = await import("./api-client");
    const fetchMock = vi.fn(
      async () =>
        new Response(null, { status: 204, headers: { "content-type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const client = createApiClient({ baseUrl: "http://api.test", getToken: () => null });
    await expect(client.request<void>("/x", { method: "DELETE" })).resolves.toBeNull();
    vi.unstubAllGlobals();
  });
});
