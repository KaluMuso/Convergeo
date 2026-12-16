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
  }) => {
    if (response.whatsapp_opt_in_at === undefined) {
      return response.notif_prefs.whatsapp;
    }
    return Boolean(response.whatsapp_opt_in_at) && response.notif_prefs.whatsapp;
  },
}));

import { VendorWhatsappOptIn } from "./vendor-whatsapp-opt-in";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("VendorWhatsappOptIn", () => {
  it("PATCHes whatsapp true when the seller ticks the box", async () => {
    getPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: false, sms: true, email: true },
      whatsapp_opt_in_at: null,
    });
    patchPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: true, sms: true, email: true },
      whatsapp_opt_in_at: "2026-12-07T12:00:00+00:00",
    });
    const user = userEvent.setup();
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor }}>
        <VendorWhatsappOptIn accessToken="tok" />
      </NextIntlClientProvider>,
    );

    const box = await screen.findByTestId("whatsapp-opt-in");
    expect(box).not.toBeChecked();

    await user.click(screen.getByLabelText(vendor.settings.notifications.whatsappOptIn));

    await waitFor(() =>
      expect(patchPreferences).toHaveBeenCalledWith({
        whatsapp: true,
      }),
    );
    await waitFor(() => expect(box).toBeChecked());
  });
});
