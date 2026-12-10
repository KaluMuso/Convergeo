// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: {
      signInWithOtp: vi.fn(),
      verifyOtp: vi.fn(),
      exchangeCodeForSession: vi.fn(),
      getSession: vi.fn(),
      signInWithPassword: vi.fn(),
      signUp: vi.fn(),
    },
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
  getRequestConfig: (fn: unknown) => fn,
}));

afterEach(() => {
  vi.unstubAllEnvs();
  cleanup();
  vi.clearAllMocks();
});

import VendorLoginPage from "./login/page";
import VendorSignupPage from "./signup/page";

const REQUIRED_COPY = /please fill this in/i;

describe("vendor auth — validation timing", () => {
  it("does not show required errors on a fresh sign-in form", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    render(
      await VendorLoginPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(screen.queryByText(REQUIRED_COPY)).not.toBeInTheDocument();
  });

  it("does not show required errors on a fresh sign-up form", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    render(
      await VendorSignupPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(screen.queryByText(REQUIRED_COPY)).not.toBeInTheDocument();
  });

  it("shows required after submit on email sign-in", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    const user = userEvent.setup();
    render(
      await VendorLoginPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    );
    await user.click(screen.getByRole("button", { name: /sign in with email/i }));
    expect(await screen.findAllByText(REQUIRED_COPY)).toHaveLength(2);
  });

  it("shows required after blur on a touched phone field", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    const user = userEvent.setup();
    render(
      await VendorSignupPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    );
    const phone = screen.getByRole("textbox", { name: /phone|mobile/i });
    await user.click(phone);
    await user.tab();
    expect(await screen.findByText(REQUIRED_COPY)).toBeInTheDocument();
  });
});
