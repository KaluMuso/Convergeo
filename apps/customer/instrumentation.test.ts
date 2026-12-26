// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

import { onRequestError } from "./instrumentation";

const captureRequestError = vi.fn();
vi.mock("@sentry/nextjs", () => ({ captureRequestError, init: vi.fn() }));

const request = {
  method: "GET",
  path: "/en/account/event-team/accept?token=abc",
  headers: { cookie: "session=1" },
};
const context = {
  routerKind: "App Router",
  routePath: "/x",
  routeType: "render",
  revalidateReason: undefined,
} as const;

describe("onRequestError", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    captureRequestError.mockClear();
  });

  it("reports a server error with the path only", async () => {
    vi.stubEnv("NEXT_RUNTIME", "nodejs");
    vi.stubEnv("SENTRY_DSN", "https://key@example.test/1");
    const error = new Error("boom");

    await onRequestError(error, request, context);

    expect(captureRequestError).toHaveBeenCalledWith(
      error,
      { method: "GET", path: "/en/account/event-team/accept", headers: {} },
      context,
    );
  });

  it("does nothing without a DSN", async () => {
    vi.stubEnv("NEXT_RUNTIME", "nodejs");
    vi.stubEnv("SENTRY_DSN", "");
    vi.stubEnv("NEXT_PUBLIC_SENTRY_DSN", "");

    await onRequestError(new Error("boom"), request, context);

    expect(captureRequestError).not.toHaveBeenCalled();
  });
});
