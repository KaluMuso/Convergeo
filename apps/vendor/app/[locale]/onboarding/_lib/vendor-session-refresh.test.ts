// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const refreshSession = vi.fn();
vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({ auth: { refreshSession } }),
}));

import { needsVendorRoleRefresh, refreshSessionForVendorRole } from "./vendor-session-refresh";

function token(roles: string[] | undefined): string {
  const payload = btoa(JSON.stringify({ app_metadata: roles ? { roles } : {} }))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `h.${payload}.s`;
}

beforeEach(() => {
  window.sessionStorage.clear();
  refreshSession.mockReset();
});
afterEach(() => vi.restoreAllMocks());

describe("needsVendorRoleRefresh", () => {
  it("is true when approved but the token has no vendor role", () => {
    expect(needsVendorRoleRefresh({ access_token: token(["customer"]) }, true)).toBe(true);
    expect(needsVendorRoleRefresh({ access_token: token(undefined) }, true)).toBe(true);
  });
  it("is false once the token carries vendor", () => {
    expect(needsVendorRoleRefresh({ access_token: token(["customer", "vendor"]) }, true)).toBe(
      false,
    );
  });
  it("is false when not approved, signed out, or the token is unreadable", () => {
    expect(needsVendorRoleRefresh({ access_token: token(["customer"]) }, false)).toBe(false);
    expect(needsVendorRoleRefresh(null, true)).toBe(false);
    expect(needsVendorRoleRefresh({ access_token: "garbage" }, true)).toBe(false);
  });
});

describe("refreshSessionForVendorRole", () => {
  const withVendor = {
    data: { session: { access_token: token(["vendor"]) } },
    error: null,
  };
  const withoutVendor = {
    data: { session: { access_token: token(["customer"]) } },
    error: null,
  };

  it("retries a failed refresh, but only up to 3 attempts per user", async () => {
    refreshSession.mockResolvedValue({
      data: { session: null },
      error: new Error("nope"),
    });
    expect(await refreshSessionForVendorRole("u1")).toBe(false);
    expect(await refreshSessionForVendorRole("u1")).toBe(false);
    expect(await refreshSessionForVendorRole("u1")).toBe(false);
    expect(await refreshSessionForVendorRole("u1")).toBe(false);
    expect(refreshSession).toHaveBeenCalledTimes(3);
  });

  it("keeps trying while the new token still lacks the vendor role, then stops", async () => {
    refreshSession.mockResolvedValue(withoutVendor);
    for (let i = 0; i < 5; i += 1) {
      await refreshSessionForVendorRole("u1");
    }
    expect(refreshSession).toHaveBeenCalledTimes(3);
  });

  it("is counted per user and cleared once the vendor role lands", async () => {
    refreshSession.mockResolvedValue(withVendor);
    expect(await refreshSessionForVendorRole("u1")).toBe(true);
    expect(window.sessionStorage.getItem("vergeo_vendor_role_refresh:u1")).toBeNull();
    refreshSession.mockResolvedValue(withoutVendor);
    await refreshSessionForVendorRole("u2");
    await refreshSessionForVendorRole("u2");
    await refreshSessionForVendorRole("u2");
    await refreshSessionForVendorRole("u2");
    expect(refreshSession).toHaveBeenCalledTimes(4);
  });
});
