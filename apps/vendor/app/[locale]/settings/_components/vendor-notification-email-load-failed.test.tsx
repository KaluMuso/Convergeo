// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

const getPreferences = vi.fn();

vi.mock("../../../../lib/account-preferences-client", () => ({
  createAccountPreferencesClient: () => ({
    getPreferences,
    patchPreferences: vi.fn(),
  }),
}));

vi.mock("./vendor-whatsapp-opt-in", () => ({
  VendorWhatsappOptIn: () => null,
}));

import { VendorNotificationPreferences } from "./vendor-notification-preferences";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("VendorNotificationPreferences email load failure", () => {
  it("shows an alert when saved email preference cannot be loaded", async () => {
    getPreferences.mockRejectedValue(new Error("offline"));
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor }}>
        <VendorNotificationPreferences accessToken="tok" />
      </NextIntlClientProvider>,
    );

    expect(
      await screen.findByText("Could not load your email alert setting. Try again."),
    ).toHaveAttribute("role", "alert");
    await waitFor(() => expect(screen.getByRole("switch", { name: /Email/ })).toBeDisabled());
  });
});
