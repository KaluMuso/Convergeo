import { afterEach, describe, expect, it, vi } from "vitest";

import {
  getCustomerAppPathUrl,
  getCustomerAppUrl,
  getCustomerProductUrl,
  getVendorStorefrontUrl,
} from "./customer-app";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("customer-app", () => {
  it("uses configured site URL in production", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://vergeo5.com/");
    expect(getCustomerAppUrl()).toBe("https://vergeo5.com");
    expect(getVendorStorefrontUrl("en", "lusaka-electronics")).toBe(
      "https://vergeo5.com/en/v/lusaka-electronics",
    );
    expect(getCustomerProductUrl("en", "phone-case")).toBe("https://vergeo5.com/en/p/phone-case");
  });

  it("falls back to the public customer origin in production without site URL", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "production");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "");
    expect(getCustomerAppUrl()).toBe("https://www.vergeo5.com");
    expect(getVendorStorefrontUrl("en", "shop")).toBe("https://www.vergeo5.com/en/v/shop");
  });

  it("keeps staging View product links on the staging customer app", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "staging");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://www.vergeo5.com");
    expect(getCustomerProductUrl("en", "phone-case")).toBe(
      "https://customer.staging.vergeo5.com/en/p/phone-case",
    );
  });

  it("uses an explicit non-production site URL on the staging plane", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "preview");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://customer.staging.vergeo5.com/");
    expect(getCustomerAppUrl()).toBe("https://customer.staging.vergeo5.com");
  });

  it("builds an absolute shareable link from the configured site URL", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://vergeo5.com/");
    expect(getCustomerAppPathUrl("/en/account/event-team/accept")).toBe(
      "https://vergeo5.com/en/account/event-team/accept",
    );
    expect(getCustomerAppPathUrl("en/x")).toBe("https://vergeo5.com/en/x");
  });
});
