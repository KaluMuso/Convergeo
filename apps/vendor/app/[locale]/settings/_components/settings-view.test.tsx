// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import common from "../../../../../../packages/i18n/messages/en/common.json";
import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { SettingsView } from "./settings-view";

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: { access_token: "t", user: { id: "u" } },
    user: { id: "u", email: "shop@example.com", phone: "" },
    loading: false,
  }),
}));
const signOutMock = vi.hoisted(() =>
  vi.fn(async (): Promise<{ error: Error | null }> => ({ error: null })),
);
vi.mock("@vergeo/auth/browser-client", () => ({
  createBrowserClient: () => ({ auth: { signOut: signOutMock } }),
}));
vi.mock("next/navigation", () => ({
  usePathname: () => "/en/settings",
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn(), push: vi.fn() }),
}));

afterEach(cleanup);

beforeEach(() => {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
});

it("hides the supplier invoice card when its feature switch is off", () => {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor, common }}>
      <ThemeProvider>
        <SettingsView locale="en" supplierInvoiceEnabled={false} />
      </ThemeProvider>
    </NextIntlClientProvider>,
  );
  expect(screen.queryByTestId("settings-supplier-invoice")).toBeNull();
});

it("renders account, notifications, payout method and language sections", () => {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor, common }}>
      <ThemeProvider>
        <SettingsView locale="en" />
      </ThemeProvider>
    </NextIntlClientProvider>,
  );
  for (const id of ["account", "notifications", "payout", "language"]) {
    expect(screen.getByTestId(`settings-${id}`)).toBeTruthy();
  }
  expect(screen.getByTestId("settings-contact").textContent).toBe("shop@example.com");
  expect(screen.getByTestId("settings-sign-out")).toBeTruthy();
  const select = screen.getByTestId("settings-locale") as HTMLSelectElement;
  expect(select.value).toBe("en");
  expect(select.options.length).toBe(4);
});

it("offers zh and sw once NEXT_PUBLIC_EXTRA_LOCALES enables them", () => {
  vi.stubEnv("NEXT_PUBLIC_EXTRA_LOCALES", "zh,sw");
  try {
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor, common }}>
        <ThemeProvider>
          <SettingsView locale="en" />
        </ThemeProvider>
      </NextIntlClientProvider>,
    );
    const select = screen.getByTestId("settings-locale") as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual([
      "en",
      "bem",
      "nya",
      "fr",
      "zh",
      "sw",
    ]);
  } finally {
    vi.unstubAllEnvs();
  }
});

it("forgets the chosen shop when the owner signs out, so a shared phone starts clean", async () => {
  document.cookie = "cv_branch=0b6f1c1e-3c1a-4d7e-9a53-2f6d2a9f4c11; Path=/";
  window.localStorage.setItem("vergeo5.vendor.orders.queue.v1", "{}");
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor, common }}>
      <ThemeProvider>
        <SettingsView locale="en" />
      </ThemeProvider>
    </NextIntlClientProvider>,
  );
  expect(document.cookie).toContain("cv_branch=0b6f1c1e");
  fireEvent.click(screen.getByTestId("settings-sign-out"));
  await waitFor(() => expect(signOutMock).toHaveBeenCalled());
  await waitFor(() => expect(document.cookie).not.toContain("cv_branch=0b6f1c1e"));
  expect(window.localStorage.getItem("vergeo5.vendor.orders.queue.v1")).toBeNull();
});

it("keeps the chosen shop and the saved orders when sign-out fails", async () => {
  document.cookie = "cv_branch=0b6f1c1e-3c1a-4d7e-9a53-2f6d2a9f4c11; Path=/";
  window.localStorage.setItem("vergeo5.vendor.orders.queue.v1", "{}");
  signOutMock.mockResolvedValueOnce({ error: new Error("offline") });
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor, common }}>
      <ThemeProvider>
        <SettingsView locale="en" />
      </ThemeProvider>
    </NextIntlClientProvider>,
  );
  fireEvent.click(screen.getByTestId("settings-sign-out"));
  await waitFor(() => expect(screen.getByText(vendor.settings.account.signOutFailed)).toBeTruthy());
  expect(document.cookie).toContain("cv_branch=0b6f1c1e");
  expect(window.localStorage.getItem("vergeo5.vendor.orders.queue.v1")).toBe("{}");
});
