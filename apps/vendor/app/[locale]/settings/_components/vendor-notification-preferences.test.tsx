// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

const getPreferences = vi.fn();
const patchPreferences = vi.fn();

vi.mock("../../../../lib/account-preferences-client", () => ({
  createAccountPreferencesClient: () => ({
    getPreferences,
    patchPreferences,
  }),
  resolveVendorWhatsappPreference: (response: {
    notif_prefs: { whatsapp: boolean };
    whatsapp_opt_in_at?: string | null;
  }) => response.notif_prefs.whatsapp,
}));

vi.mock("./vendor-whatsapp-opt-in", () => ({
  VendorWhatsappOptIn: () => null,
}));

import { VendorNotificationPreferences } from "./vendor-notification-preferences";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("VendorNotificationPreferences", () => {
  it("PATCHes sms when the seller toggles SMS", async () => {
    getPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: true, sms: true, email: true },
    });
    patchPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: true, sms: false, email: true },
    });
    const user = userEvent.setup();
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor }}>
        <VendorNotificationPreferences accessToken="tok" />
      </NextIntlClientProvider>,
    );

    const sms = await screen.findByTestId("vendor-pref-sms");
    expect(sms).toBeChecked();
    await user.click(sms);
    await waitFor(() => expect(patchPreferences).toHaveBeenCalledWith({ sms: false }));
  });
});
