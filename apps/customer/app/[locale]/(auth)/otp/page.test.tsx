// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { redirectMock } = vi.hoisted(() => ({
  redirectMock: vi.fn((path: string) => {
    throw new Error(`NEXT_REDIRECT:${path}`);
  }),
}));

vi.mock("next/navigation", () => ({
  redirect: redirectMock,
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
  // `@vergeo/i18n` calls this at module-import time to register its request
  // config (packages/i18n/src/request.ts) — never invoked directly by this
  // test, but it must exist on the mock or importing `@vergeo/i18n` throws.
  getRequestConfig: (fn: unknown) => fn,
}));

// Captures the exact props reaching the shared OtpForm — the direct proof
// that this route wires `portal="vendor"` (so verifyOtp never touches
// Customer's onboarding/preferences path — see post-auth-navigation.ts) and
// never invents a Vendor-specific Supabase verification implementation of
// its own.
const { otpFormPropsCalls } = vi.hoisted(() => ({ otpFormPropsCalls: [] as unknown[] }));
vi.mock("../_components/otp-form", () => ({
  OtpForm: (props: unknown) => {
    otpFormPropsCalls.push(props);
    return null;
  },
}));

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.clearAllMocks();
  otpFormPropsCalls.length = 0;
});

import OtpPage from "./page";

describe("customer otp page", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
  });

  it("redirects to /login when the phone query param is missing", async () => {
    await expect(
      OtpPage({ params: Promise.resolve({ locale: "en" }), searchParams: Promise.resolve({}) }),
    ).rejects.toThrow("NEXT_REDIRECT:/en/login");
  });

  it("redirects to /login when WhatsApp sign-in is off, even with a phone", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "false");
    await expect(
      OtpPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({ phone: "+260970000004" }),
      }),
    ).rejects.toThrow("NEXT_REDIRECT:/en/login");
    expect(otpFormPropsCalls).toHaveLength(0);
  });

  it("renders the code form when WhatsApp sign-in is on", async () => {
    render(
      await OtpPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({ phone: "+260970000004" }),
      }),
    );
    expect(otpFormPropsCalls).toHaveLength(1);
  });
});
