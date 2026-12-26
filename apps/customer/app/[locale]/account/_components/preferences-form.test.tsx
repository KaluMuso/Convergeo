// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import common from "../../../../../../packages/i18n/messages/en/common.json";

const patchPreferences = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
  usePathname: () => "/en/account/preferences",
}));

vi.mock("./account-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./account-api")>();
  return {
    ...actual,
    createAccountApiClient: () => ({ patchPreferences }),
  };
});

import { PreferencesForm, type PreferencesFormLabels } from "./preferences-form";

function renderForm(initialPrefs: { whatsapp: boolean; sms: boolean; email: boolean }) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ common }}>
      <ThemeProvider>
        <PreferencesForm
          accessToken="token"
          locale="en"
          initialPrefs={initialPrefs}
          labels={labels}
          localeSwitcherLabels={localeSwitcherLabels}
        />
      </ThemeProvider>
    </NextIntlClientProvider>,
  );
}

const localeSwitcherLabels = {
  ariaLabel: "Language",
  names: { en: "English", bem: "Bemba", nya: "Nyanja", fr: "French" },
};

const labels: PreferencesFormLabels = {
  themeTitle: "Display",
  themeDescription: "Theme",
  themeLight: "Light",
  themeDark: "Dark",
  themeSystem: "System",
  notificationsTitle: "Notifications",
  whatsapp: "WhatsApp",
  whatsappHelp: "Order updates",
  email: "Email",
  emailHelp: "Email help",
  offers: "Send me offers",
  offersHelp: "Offers help",
  save: "Save",
  saving: "Saving",
  saved: "Saved",
  error: "Error",
};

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

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("PreferencesForm", () => {
  it("shows WhatsApp off when the API reports no opt-in timestamp", () => {
    renderForm({ whatsapp: false, sms: true, email: true });

    expect(screen.getByRole("switch", { name: /WhatsApp/ })).not.toBeChecked();
  });

  it("offers WhatsApp, email and offers, and no SMS switch", () => {
    renderForm({ whatsapp: true, sms: true, email: true });

    const names = screen.getAllByRole("switch").map((el) => el.getAttribute("id"));
    expect(names.filter((id) => id?.startsWith("pref-"))).toEqual([
      "pref-whatsapp",
      "pref-email",
      "pref-offers",
    ]);
  });

  it("sends whatsapp true when the buyer turns the toggle on and saves", async () => {
    patchPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: true, sms: true, email: true },
      whatsapp_opt_in_at: "2026-12-07T12:00:00+00:00",
      onboarding: { interests: [], completed_at: null },
    });
    const user = userEvent.setup();
    renderForm({ whatsapp: false, sms: true, email: true });

    await user.click(screen.getByRole("switch", { name: /WhatsApp/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(patchPreferences).toHaveBeenCalledWith({ whatsapp: true }),
    );
    await waitFor(() => expect(screen.getByRole("switch", { name: /WhatsApp/ })).toBeChecked());
  });

  it("shows Send me offers off when the API has no choice stored", () => {
    renderForm({ whatsapp: true, sms: true, email: true });

    expect(screen.getByRole("switch", { name: /Send me offers/ })).not.toBeChecked();
  });

  it("sends marketing_email true only after the buyer switches offers on", async () => {
    patchPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: true, sms: true, email: true, marketing_email: true },
      onboarding: { interests: [], completed_at: null },
    });
    const user = userEvent.setup();
    renderForm({ whatsapp: true, sms: true, email: true });

    await user.click(screen.getByRole("switch", { name: /Send me offers/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(patchPreferences).toHaveBeenCalledWith({ marketing_email: true }),
    );
  });

  it("says Saved without calling the API when nothing changed", async () => {
    const user = userEvent.setup();
    renderForm({ whatsapp: true, sms: true, email: true });

    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(patchPreferences).not.toHaveBeenCalled();
  });

  it("never re-sends an untouched offers switch from a tab left open", async () => {
    patchPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: false, sms: true, email: true, marketing_email: false },
      onboarding: { interests: [], completed_at: null },
    });
    const user = userEvent.setup();
    renderForm({ whatsapp: true, sms: true, email: true, marketing_email: true } as never);

    await user.click(screen.getByRole("switch", { name: /WhatsApp/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(patchPreferences).toHaveBeenCalledWith({ whatsapp: false }));
    await waitFor(() =>
      expect(screen.getByRole("switch", { name: /Send me offers/ })).not.toBeChecked(),
    );
  });
});
