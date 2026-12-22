import { describe, expect, it } from "vitest";

import {
  adminItemHref,
  adminRouteAllowedByAlternateItem,
  resolveAdminActiveItem,
} from "../app/[locale]/_components/admin-nav-config";

import { resolveAdminNavCapabilities } from "./admin-nav-capabilities";

describe("admin-nav-config", () => {
  it("builds locale-aware hrefs", () => {
    expect(adminItemHref("en", "")).toBe("/en");
    expect(adminItemHref("en", "kyc")).toBe("/en/kyc");
  });

  it("resolves nested admin routes", () => {
    expect(resolveAdminActiveItem("/kyc/123")).toBe("kyc");
    expect(resolveAdminActiveItem("/config/flags")).toBe("config");
    expect(resolveAdminActiveItem("/clips/analytics")).toBe("clips");
    expect(resolveAdminActiveItem("/orders/returns")).toBe("orders");
    expect(resolveAdminActiveItem("/")).toBe("home");
  });

  it("allows support.manage for /orders/returns only among order routes", () => {
    const supportOnly = resolveAdminNavCapabilities(["support.manage"]);
    expect(adminRouteAllowedByAlternateItem("/orders/returns", supportOnly)).toBe(true);
    expect(adminRouteAllowedByAlternateItem("/orders/returns/", supportOnly)).toBe(true);
    expect(adminRouteAllowedByAlternateItem("/orders", supportOnly)).toBe(false);
    expect(adminRouteAllowedByAlternateItem("/orders/search", supportOnly)).toBe(false);
    expect(adminRouteAllowedByAlternateItem("/orders/local-order", supportOnly)).toBe(false);
    expect(adminRouteAllowedByAlternateItem("/orders/dispatch", supportOnly)).toBe(false);
  });
});
