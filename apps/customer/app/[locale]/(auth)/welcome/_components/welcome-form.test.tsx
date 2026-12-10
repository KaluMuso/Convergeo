// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const completeOnboarding = vi.fn();
const patchPreferences = vi.fn();
const push = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
  usePathname: () => "/en/welcome",
}));

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: async () => ({
    auth: { getSession: async () => ({ data: { session: { access_token: "tok" } } }) },
  }),
}));

vi.mock("../../../account/_components/account-api", () => ({
  createAccountApiClient: () => ({
    completeOnboarding,
    patchPreferences,
  }),
  patchWhatsappOptInIfTicked: async (
    patch: (body: { whatsapp: boolean }) => Promise<unknown>,
    ticked: boolean,
  ) => {
    if (ticked) await patch({ whatsapp: true });
  },
}));

import { WelcomeForm, type WelcomeFormLabels } from "./welcome-form";

const labels: WelcomeFormLabels = {
  languageLabel: "Language",
  interestsLabel: "Interests",
  interestsHelp: "Pick one",
  interests: {
    electronics: "Electronics",
    fashion: "Fashion",
    groceries: "Groceries",
    services: "Services",
    events: "Events",
  },
  continue: "Continue",
  continuing: "Saving",
  skip: "Skip",
  error: "Error",
  whatsappOptIn: "WhatsApp updates",
  whatsappStopHint: "Reply STOP to opt out.",
};

const localeSwitcherLabels = {
  ariaLabel: "Language",
  names: { en: "English", bem: "Bemba", nya: "Nyanja", fr: "French" },
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("WelcomeForm WhatsApp opt-in", () => {
  it("does not PATCH preferences when the box is left unticked", async () => {
    completeOnboarding.mockResolvedValue({});
    const user = userEvent.setup();
    render(<WelcomeForm locale="en" labels={labels} localeSwitcherLabels={localeSwitcherLabels} />);

    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() => expect(completeOnboarding).toHaveBeenCalled());
    expect(patchPreferences).not.toHaveBeenCalled();
  });

  it("PATCHes whatsapp true when the buyer ticks the box", async () => {
    completeOnboarding.mockResolvedValue({});
    patchPreferences.mockResolvedValue({});
    const user = userEvent.setup();
    render(<WelcomeForm locale="en" labels={labels} localeSwitcherLabels={localeSwitcherLabels} />);

    await user.click(screen.getByLabelText("WhatsApp updates"));
    await user.click(screen.getByRole("button", { name: "Continue" }));

    await waitFor(() =>
      expect(patchPreferences).toHaveBeenCalledWith({
        whatsapp: true,
      }),
    );
  });
});
