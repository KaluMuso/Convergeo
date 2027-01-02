// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const { signUp, exchange, push } = vi.hoisted(() => ({
  signUp: vi.fn(),
  exchange: vi.fn(),
  push: vi.fn(),
}));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: {
      signInWithOtp: vi.fn(),
      verifyOtp: vi.fn(),
      exchangeCodeForSession: exchange,
      getSession: vi.fn(),
      signInWithPassword: vi.fn(),
      signUp,
    },
  }),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
  // `@vergeo/i18n` calls this at module-import time to register its request
  // config (packages/i18n/src/request.ts) — never invoked directly by this
  // test, but it must exist on the mock or importing `@vergeo/i18n` throws.
  getRequestConfig: (fn: unknown) => fn,
}));

afterEach(() => {
  vi.unstubAllEnvs();
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState({}, "", "/");
  vi.clearAllMocks();
});

import VendorLoginPage from "../login/page";

import VendorSignupPage from "./page";

/**
 * Start selling → sign-up → KYC: a new seller must be able to create an account
 * on the vendor app without an invite. Renders the real page and shell.
 */
describe("vendor signup page", () => {
  it("renders seller sign-up by email only, even with WhatsApp sign-in on, and a way back to sign-in", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    render(
      await VendorSignupPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    );

    expect(
      screen.getByRole("heading", { name: /create your seller account/i }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("textbox", { name: /phone|mobile|whatsapp/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByTestId("phone-signin-toggle")).not.toBeInTheDocument();
    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /sign in/i })).toHaveAttribute("href", "/en/login");
  });

  it("offers email sign-up when phone OTP is off", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    render(
      await VendorSignupPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    );

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /create|sign up/i })).toBeInTheDocument();
  });

  it("renders nothing for an unknown locale", async () => {
    const out = await VendorSignupPage({
      params: Promise.resolve({ locale: "xx" }),
      searchParams: Promise.resolve({}),
    });
    expect(out).toBeNull();
  });
});

it.each(["WhatsApp/2.0", "[FBAN/FBIOS;FBAV/1]"])("keeps email inputs in %s", async (ua) => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(ua);
  const params = Promise.resolve({ locale: "en" });
  const page = await VendorSignupPage({ params, searchParams: Promise.resolve({}) });
  const { rerender } = render(page);
  expect(screen.getByText("Open in your browser")).toBeVisible();
  const email = screen.getByLabelText(/email address/i);
  fireEvent.change(email, { target: { value: "seller@example.org" } });
  rerender(await VendorSignupPage({ params, searchParams: Promise.resolve({}) }));
  expect(screen.getByLabelText(/email address/i)).toHaveValue("seller@example.org");
});

it("exchanges the confirmation code and forwards only the campaign destination", async () => {
  const params = Promise.resolve({ locale: "en" });
  signUp.mockResolvedValue({ data: { session: null }, error: null });
  const { container, unmount } = render(
    await VendorSignupPage({
      params,
      searchParams: Promise.resolve({ type: "events", src: "wa", next: "/en/orders" }),
    }),
  );
  fireEvent.change(screen.getByLabelText(/email address/i), {
    target: { value: "seller@example.org" },
  });
  fireEvent.change(container.querySelector("input[type=password]")!, {
    target: { value: "Fixture-3456!" },
  });
  fireEvent.submit(container.querySelector("form")!);
  await waitFor(() => expect(signUp).toHaveBeenCalledOnce());
  const callback = new URL(signUp.mock.calls[0]![0].options.emailRedirectTo);
  expect(callback.pathname).toBe("/en/login");
  unmount();
  callback.searchParams.set("code", "fixture");
  window.history.replaceState({}, "", callback);
  exchange.mockResolvedValue({ error: null });
  render(
    await VendorLoginPage({
      params,
      searchParams: Promise.resolve({ next: callback.searchParams.get("next")! }),
    }),
  );
  await waitFor(() => expect(push).toHaveBeenCalledWith("/en/onboarding?type=events&src=wa"));
  expect(exchange).toHaveBeenCalledWith("fixture");
});
