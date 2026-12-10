// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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
  // `@vergeo/i18n` calls this at module-import time to register its request
  // config (packages/i18n/src/request.ts) — never invoked directly by this
  // test, but it must exist on the mock or importing `@vergeo/i18n` throws.
  getRequestConfig: (fn: unknown) => fn,
}));

beforeEach(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
});

afterEach(() => {
  vi.unstubAllEnvs();
  cleanup();
  vi.clearAllMocks();
});

import VendorLoginPage from "./page";

async function renderVendorLoginPage(
  props: {
    params?: Promise<{ locale: string }>;
    searchParams?: Promise<{ next?: string }>;
  } = {},
) {
  const page = await VendorLoginPage({
    params: props.params ?? Promise.resolve({ locale: "en" }),
    searchParams: props.searchParams ?? Promise.resolve({}),
  });
  return render(<ThemeProvider>{page}</ThemeProvider>);
}

/**
 * PR-D root cause: this page previously passed `phoneEnabled={false}` to the
 * shared `AuthLoginShell`, so Vendor had NO UI path to phone-OTP login even
 * though certification config (E2E_VENDOR_TEST_PHONE/OTP) and the seed
 * contract already assumed one existed. Renders the REAL page (real
 * `@vergeo/i18n` messages, real `AuthLoginShell`/`PhoneForm`/`EmailForm`) so a
 * future revert of the `phoneEnabled` prop fails this test, not just a
 * shell-level unit test that never touches the actual page wiring.
 */
describe("vendor login page", () => {
  it("renders email/password by default while phone OTP is off, with phone reachable via toggle", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "");
    const user = userEvent.setup();
    await renderVendorLoginPage();

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /phone|mobile/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /phone|mobile/i }));
    expect(screen.getByRole("textbox", { name: /phone|mobile/i })).toBeInTheDocument();
  });

  it("renders phone login by default once phone OTP is enabled, with email reachable via toggle", async () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    const user = userEvent.setup();
    await renderVendorLoginPage();

    expect(screen.getByRole("textbox", { name: /phone|mobile/i })).toBeInTheDocument();
    expect(screen.queryByLabelText(/email address/i)).not.toBeInTheDocument();

    const help = screen.getByText(/no code\?/i).closest("div");
    expect(help).not.toBeNull();
    const toggle = within(help as HTMLElement).getByRole("button", { name: /use email instead/i });
    // #1376: interactive help must not be a <p> — browsers reparent <button> on parse.
    expect(toggle.closest("p")).toBeNull();
    await user.click(toggle);

    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^password/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /forgot password/i })).toHaveAttribute(
      "href",
      "/en/reset-password",
    );
  });

  it("links new sellers to self-serve sign-up (no invite needed)", async () => {
    await renderVendorLoginPage();

    expect(screen.getByRole("link", { name: /create a seller account/i })).toHaveAttribute(
      "href",
      "/en/signup",
    );
  });
});
