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
  it("refreshes once, then not again in the same tab", async () => {
    refreshSession.mockResolvedValue({
      data: { session: { access_token: "x" } },
      error: null,
    });
    expect(await refreshSessionForVendorRole()).toBe(true);
    expect(await refreshSessionForVendorRole()).toBe(false);
    expect(refreshSession).toHaveBeenCalledOnce();
  });
  it("returns false when the refresh fails", async () => {
    refreshSession.mockResolvedValue({
      data: { session: null },
      error: new Error("nope"),
    });
    expect(await refreshSessionForVendorRole()).toBe(false);
  });
});
