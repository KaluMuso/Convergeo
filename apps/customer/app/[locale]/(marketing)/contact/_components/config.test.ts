import { afterEach, describe, expect, it, vi } from "vitest";

import {
  buildWhatsappLink,
  getSupportPhoneDisplay,
  getSupportPhoneTelHref,
  getSupportWhatsappNumber,
} from "./config";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("support WhatsApp config", () => {
  it.each(["production", "preview", "development"])(
    "is hidden when env is unset or blank (VERCEL_ENV=%s)",
    (vercelEnv) => {
      vi.stubEnv("VERCEL_ENV", vercelEnv);
      vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "");
      expect(getSupportWhatsappNumber()).toBeNull();
      expect(getSupportPhoneDisplay()).toBeNull();
      expect(getSupportPhoneTelHref()).toBeNull();
      expect(buildWhatsappLink()).toBeNull();
      vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "   ");
      expect(getSupportWhatsappNumber()).toBeNull();
    },
  );

  it("uses the configured number (digits only) with prefill", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("VERCEL_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "+260 971 234 567");
    expect(buildWhatsappLink("hi there")).toBe("https://wa.me/260971234567?text=hi%20there");
    expect(getSupportPhoneDisplay()).toBe("+260971234567");
    expect(getSupportPhoneTelHref()).toBe("tel:+260971234567");
  });
});
