import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { revalidateTag, revalidatePath } = vi.hoisted(() => ({
  revalidateTag: vi.fn(),
  revalidatePath: vi.fn(),
}));

vi.mock("next/cache", () => ({
  revalidateTag,
  revalidatePath,
}));

import { POST } from "./route";

function postRequest(
  secret: string | null,
  body: { tags?: string[]; paths?: string[] } = { tags: ["reviews:product-1"] },
): NextRequest {
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (secret) {
    headers["x-revalidate-secret"] = secret;
  }
  return new NextRequest("http://localhost/api/revalidate", {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });
}

describe("POST /api/revalidate", () => {
  beforeEach(() => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it("returns 503 when CUSTOMER_REVALIDATE_SECRET is unset", async () => {
    vi.stubEnv("CUSTOMER_REVALIDATE_SECRET", "");
    const res = await POST(postRequest("any"));
    expect(res.status).toBe(503);
  });

  it("returns 401 when the secret header does not match", async () => {
    vi.stubEnv("CUSTOMER_REVALIDATE_SECRET", "expected-secret");
    const res = await POST(postRequest("wrong-secret"));
    expect(res.status).toBe(401);
  });

  it("accepts a matching secret and busts tags", async () => {
    vi.stubEnv("CUSTOMER_REVALIDATE_SECRET", "expected-secret");
    const res = await POST(postRequest("expected-secret", { tags: ["reviews:abc"] }));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(revalidateTag).toHaveBeenCalledWith("reviews:abc");
  });
});
