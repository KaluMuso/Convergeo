import { describe, expect, it, vi } from "vitest";

const maybeSingle = vi.fn();

vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({})),
}));

vi.mock("@vergeo/auth/server-client", () => ({
  createServerClient: () => ({
    from: () => ({
      select: () => ({
        eq: () => ({
          maybeSingle,
        }),
      }),
    }),
  }),
}));

describe("clipsCustomerEnabled", () => {
  it("returns true only when the flag row is enabled", async () => {
    const { clipsCustomerEnabled } = await import("./clips-customer-flag");
    maybeSingle.mockResolvedValueOnce({ data: { enabled: true } });
    await expect(clipsCustomerEnabled()).resolves.toBe(true);

    maybeSingle.mockResolvedValueOnce({ data: { enabled: false } });
    await expect(clipsCustomerEnabled()).resolves.toBe(false);

    maybeSingle.mockResolvedValueOnce({ data: null });
    await expect(clipsCustomerEnabled()).resolves.toBe(false);
  });

  it("fails closed when the flag cannot be read", async () => {
    const { clipsCustomerEnabled } = await import("./clips-customer-flag");
    maybeSingle.mockRejectedValueOnce(new Error("network"));
    await expect(clipsCustomerEnabled()).resolves.toBe(false);
  });
});
