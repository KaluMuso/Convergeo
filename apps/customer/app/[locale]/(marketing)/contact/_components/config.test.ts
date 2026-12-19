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
  it("is hidden in production when env is unset", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("VERCEL_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "");
    expect(getSupportWhatsappNumber()).toBeNull();
    expect(getSupportPhoneDisplay()).toBeNull();
    expect(getSupportPhoneTelHref()).toBeNull();
    expect(buildWhatsappLink()).toBeNull();
  });

  it("uses the pilot default in development when env is unset", () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "");
    expect(getSupportWhatsappNumber()).toBe("260761359005");
    expect(getSupportPhoneDisplay()).toBe("+260761359005");
    expect(buildWhatsappLink()).toBe("https://wa.me/260761359005");
  });

  it("uses the configured number (digits only) with prefill", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("VERCEL_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "+260 971 234 567");
    expect(buildWhatsappLink("hi there")).toBe("https://wa.me/260971234567?text=hi%20there");
    expect(getSupportPhoneDisplay()).toBe("+260971234567");
    expect(getSupportPhoneTelHref()).toBe("tel:+260971234567");
  });
});
