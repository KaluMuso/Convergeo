import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { _resetRevalidateNonceStoreForTests } from "../../../lib/cache/revalidate-nonce-store";
import { signRevalidatePayload } from "../../../lib/cache/revalidate-auth";
import { _resetRevalidateRateLimitForTests } from "../../../lib/cache/revalidate-rate-limit";

vi.mock("next/cache", () => ({
  revalidateTag: vi.fn(),
  revalidatePath: vi.fn(),
}));

vi.mock("../../../lib/cache/on-demand-revalidate-flag", () => ({
  onDemandRevalidateEnabled: vi.fn(),
  revalidateSecretConfigured: vi.fn(() => true),
}));

const { onDemandRevalidateEnabled } = await import("../../../lib/cache/on-demand-revalidate-flag");

const { POST } = await import("./route");

const SECRET = "test-revalidate-secret-min-16";

function signedRequest(body: { tags: string[]; ts: number; nonce: string }) {
  const signature = signRevalidatePayload(body, SECRET);
  return new Request("http://localhost/api/revalidate", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-revalidate-signature": signature,
      "x-forwarded-for": "203.0.113.10",
    },
    body: JSON.stringify(body),
  });
}

describe("POST /api/revalidate", () => {
  beforeEach(() => {
    _resetRevalidateNonceStoreForTests();
    _resetRevalidateRateLimitForTests();
    vi.mocked(onDemandRevalidateEnabled).mockResolvedValue(true);
    process.env.REVALIDATE_SECRET = SECRET;
  });

  afterEach(() => {
    delete process.env.REVALIDATE_SECRET;
  });

  it("returns 204 for a valid signed request", async () => {
    const now = Math.floor(Date.now() / 1000);
    const response = await POST(
      signedRequest({
        tags: ["listing:00000000-0000-4000-8000-000000000001"],
        ts: now,
        nonce: "nonce-valid-001",
      }) as never,
    );
    expect(response.status).toBe(204);
  });

  it("rejects a bad signature with 401", async () => {
    const now = Math.floor(Date.now() / 1000);
    const payload = {
      tags: ["listing:00000000-0000-4000-8000-000000000001"],
      ts: now,
      nonce: "nonce-bad-sig-01",
    };
    const body = JSON.stringify(payload);
    const headers = new Headers({
      "Content-Type": "application/json",
      "x-revalidate-signature": "deadbeef".repeat(8),
      "x-forwarded-for": "203.0.113.11",
    });
    const response = await POST(
      new Request("http://localhost/api/revalidate", {
        method: "POST",
        headers,
        body,
      }) as never,
    );
    expect(response.status).toBe(401);
  });

  it("rejects replayed nonce with 400", async () => {
    const now = Math.floor(Date.now() / 1000);
    const body = {
      tags: ["product:sample-slug"],
      ts: now,
      nonce: "nonce-replay-001",
    };
    const first = await POST(signedRequest(body) as never);
    expect(first.status).toBe(204);
    const second = await POST(signedRequest(body) as never);
    expect(second.status).toBe(400);
  });

  it("rejects stale timestamp", async () => {
    const response = await POST(
      signedRequest({
        tags: ["vendor:acme-shop"],
        ts: Math.floor(Date.now() / 1000) - 120,
        nonce: "nonce-stale-ts-01",
      }) as never,
    );
    expect(response.status).toBe(400);
  });

  it("rejects future timestamp beyond skew", async () => {
    const response = await POST(
      signedRequest({
        tags: ["vendor:acme-shop"],
        ts: Math.floor(Date.now() / 1000) + 30,
        nonce: "nonce-future-ts-1",
      }) as never,
    );
    expect(response.status).toBe(400);
  });

  it("rejects unknown tag prefix", async () => {
    const now = Math.floor(Date.now() / 1000);
    const response = await POST(
      signedRequest({
        tags: ["evil:tag"],
        ts: now,
        nonce: "nonce-bad-prefix1",
      }) as never,
    );
    expect(response.status).toBe(400);
  });

  it("rejects too many tags", async () => {
    const now = Math.floor(Date.now() / 1000);
    const tags = Array.from({ length: 51 }, (_, i) => `listing:id-${i}`);
    const response = await POST(
      signedRequest({
        tags,
        ts: now,
        nonce: "nonce-too-many-tags",
      }) as never,
    );
    expect(response.status).toBe(400);
  });

  it("returns 404 when flag is OFF", async () => {
    vi.mocked(onDemandRevalidateEnabled).mockResolvedValue(false);
    const now = Math.floor(Date.now() / 1000);
    const response = await POST(
      signedRequest({
        tags: ["listing:00000000-0000-4000-8000-000000000002"],
        ts: now,
        nonce: "nonce-flag-off-001",
      }) as never,
    );
    expect(response.status).toBe(404);
  });

  it("fails closed when secret is missing", async () => {
    delete process.env.REVALIDATE_SECRET;
    const now = Math.floor(Date.now() / 1000);
    const response = await POST(
      signedRequest({
        tags: ["category:00000000-0000-4000-8000-000000000003"],
        ts: now,
        nonce: "nonce-no-secret-01",
      }) as never,
    );
    expect(response.status).toBe(401);
  });
});
