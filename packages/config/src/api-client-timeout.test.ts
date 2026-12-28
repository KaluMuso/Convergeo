import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { API_READ_TIMEOUT_MS, createApiClient } from "./api-client";

const client = createApiClient({ baseUrl: "https://api.example.com" });

function abortError(): DOMException {
  return new DOMException("aborted", "AbortError");
}

/** A server that never answers; it only gives up when the signal aborts. */
function hangingFetch() {
  return vi.fn(
    (_url: string, init: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        if (init.signal?.aborted) {
          reject(abortError());
        }
        init.signal?.addEventListener("abort", () => reject(abortError()));
      }),
  );
}

async function settled(promise: Promise<unknown>) {
  const outcome = { done: false };
  promise.catch(() => undefined).finally(() => (outcome.done = true));
  await vi.advanceTimersByTimeAsync(0);
  return outcome;
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("createApiClient read timeout", () => {
  it("fails a hung read with network_error once the limit passes", async () => {
    vi.stubGlobal("fetch", hangingFetch());

    const read = client.request("/listings");
    const failure = expect(read).rejects.toMatchObject({ code: "network_error", status: 0 });
    const outcome = await settled(read);

    await vi.advanceTimersByTimeAsync(API_READ_TIMEOUT_MS - 1);
    expect(outcome.done).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    await failure;
  });

  it("fails a read whose body hangs instead of returning an empty result", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_url: string, init: RequestInit) => ({
        ok: true,
        status: 200,
        headers: new Headers({ "content-type": "application/json" }),
        json: () =>
          new Promise((_resolve, reject) => {
            init.signal?.addEventListener("abort", () => reject(abortError()));
          }),
      })),
    );

    const failure = expect(client.request("/listings")).rejects.toMatchObject({
      code: "network_error",
    });
    await vi.advanceTimersByTimeAsync(API_READ_TIMEOUT_MS);
    await failure;
  });

  it("leaves a large download running when the caller says so", async () => {
    const fetchMock = hangingFetch();
    vi.stubGlobal("fetch", fetchMock);

    const outcome = await settled(client.request("/scan-sync", { noTimeout: true }));
    await vi.advanceTimersByTimeAsync(API_READ_TIMEOUT_MS * 10);

    expect(outcome.done).toBe(false);
    expect(fetchMock.mock.calls[0]?.[1]).not.toHaveProperty("noTimeout");
  });

  it("limits a HEAD like any other read", async () => {
    vi.stubGlobal("fetch", hangingFetch());

    const failure = expect(client.request("/listings", { method: "HEAD" })).rejects.toMatchObject({
      code: "network_error",
    });
    await vi.advanceTimersByTimeAsync(API_READ_TIMEOUT_MS);
    await failure;
  });

  it("fails straight away when the caller's signal is already aborted", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const caller = new AbortController();
    caller.abort();

    await expect(client.request("/listings", { signal: caller.signal })).rejects.toMatchObject({
      code: "network_error",
    });
  });

  it("passes a write the caller's own signal unchanged", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    const caller = new AbortController();

    await client.request("/orders", { method: "POST", signal: caller.signal });

    expect(fetchMock.mock.calls[0]?.[1].signal).toBe(caller.signal);
  });

  it.each(["POST", "PUT", "PATCH", "DELETE"])("leaves a slow %s running", async (method) => {
    const fetchMock = hangingFetch();
    vi.stubGlobal("fetch", fetchMock);

    const outcome = await settled(client.request("/orders", { method }));
    await vi.advanceTimersByTimeAsync(API_READ_TIMEOUT_MS * 10);

    expect(outcome.done).toBe(false);
    expect(fetchMock.mock.calls[0]?.[1].signal).toBeUndefined();
  });

  it("still honours the caller's own signal on a read", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const caller = new AbortController();

    const failure = expect(
      client.request("/listings", { signal: caller.signal }),
    ).rejects.toMatchObject({ code: "network_error" });
    await vi.advanceTimersByTimeAsync(0);
    caller.abort();
    await failure;
  });

  it("leaves no timer behind after a read succeeds", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));

    await client.request("/listings");

    expect(vi.getTimerCount()).toBe(0);
  });
});
