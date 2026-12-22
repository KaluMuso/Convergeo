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
}));

vi.mock("./vendor-whatsapp-opt-in", () => ({
  VendorWhatsappOptIn: () => <div data-testid="vendor-whatsapp" />,
}));

import { VendorNotificationPreferences } from "./vendor-notification-preferences";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function renderPrefs() {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor }}>
      <VendorNotificationPreferences accessToken="tok" />
    </NextIntlClientProvider>,
  );
}

const saved = { notif_prefs: { whatsapp: true, sms: true, email: true } };

describe("VendorNotificationPreferences", () => {
  it("lists WhatsApp then email, and no SMS switch", async () => {
    getPreferences.mockResolvedValue(saved);
    renderPrefs();

    const email = await screen.findByRole("switch", { name: /Email/ });
    await waitFor(() => expect(email).toBeChecked());
    expect(screen.queryByRole("switch", { name: /SMS/ })).toBeNull();
    expect(
      screen.getByTestId("vendor-whatsapp").compareDocumentPosition(email) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("PATCHes only email when the seller turns it off", async () => {
    getPreferences.mockResolvedValue(saved);
    patchPreferences.mockResolvedValue({
      notif_prefs: { whatsapp: true, sms: true, email: false },
    });
    const user = userEvent.setup();
    renderPrefs();

    const email = await screen.findByRole("switch", { name: /Email/ });
    await waitFor(() => expect(email).toBeEnabled());
    await user.click(email);

    await waitFor(() => expect(patchPreferences).toHaveBeenCalledWith({ email: false }));
    expect(email).not.toBeChecked();
  });

  it("puts the switch back and says so when saving fails", async () => {
    getPreferences.mockResolvedValue(saved);
    patchPreferences.mockRejectedValue(new Error("offline"));
    const user = userEvent.setup();
    renderPrefs();

    const email = await screen.findByRole("switch", { name: /Email/ });
    await waitFor(() => expect(email).toBeEnabled());
    await user.click(email);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(email).toBeChecked();
  });

  it("keeps the switch disabled when the saved value cannot be loaded", async () => {
    getPreferences.mockRejectedValue(new Error("offline"));
    renderPrefs();

    await waitFor(() => expect(getPreferences).toHaveBeenCalled());
    expect(screen.getByRole("switch", { name: /Email/ })).toBeDisabled();
  });
});
