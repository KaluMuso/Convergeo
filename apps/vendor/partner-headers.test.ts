// @vitest-environment node
import { unstable_getResponseFromNextConfig } from "next/experimental/testing/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import nextConfig from "./next.config";

async function policy(path: string) {
  const response = await unstable_getResponseFromNextConfig({
    url: `https://example.test${path}`,
    nextConfig,
  });
  return response.headers.get("permissions-policy");
}

describe("Partner camera policy", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("allows only same-origin camera on the enabled Receive page", async () => {
    vi.stubEnv("NEXT_PUBLIC_PARTNER_A_DEMO_ENABLED", "true");
    for (const locale of ["en", "bem", "nya", "fr", "zh", "sw"]) {
      expect(await policy(`/${locale}/partner/receive`)).toBe(
        "camera=(self), microphone=(), geolocation=(), browsing-topics=(), payment=(), usb=()",
      );
    }
  });

  it("keeps the camera blocked on other partner and vendor pages", async () => {
    vi.stubEnv("NEXT_PUBLIC_PARTNER_A_DEMO_ENABLED", "true");
    for (const path of [
      "/en/partner",
      "/bem/partner/send",
      "/nya/partner/handover",
      "/en/partner/report",
      "/fr/partner/manager",
      "/en/partner/receive/extra",
      "/en/partner/receive-more",
      "/en/orders",
      "/en/profile",
    ]) {
      expect(await policy(path), path).toMatch(/^camera=\(\),/);
    }
  });

  it("denies camera when the demo is off", async () => {
    vi.stubEnv("NEXT_PUBLIC_PARTNER_A_DEMO_ENABLED", "false");
    expect(await policy("/en/partner/receive")).toMatch(/^camera=\(\),/);
  });
});
