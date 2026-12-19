import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ flagOn: false }));

class NotFoundError extends Error {}

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new NotFoundError("NEXT_NOT_FOUND");
  },
}));
vi.mock("next-intl/server", () => ({ setRequestLocale: () => undefined }));
vi.mock("@vergeo/i18n", () => ({
  loadNamespace: async () => ({}),
  LOCALES: ["en"],
}));
vi.mock("../../../../lib/social/flag-server", () => ({
  socialContactsEnabled: async () => mocks.flagOn,
}));

import PeopleLayout from "./layout";

beforeEach(() => {
  mocks.flagOn = false;
});

describe("people layout", () => {
  it("404s while the social_contacts flag is off", async () => {
    await expect(
      PeopleLayout({
        children: null,
        params: Promise.resolve({ locale: "en" }),
      }),
    ).rejects.toBeInstanceOf(NotFoundError);
  });

  it("renders when the flag is on", async () => {
    mocks.flagOn = true;
    const element = await PeopleLayout({
      children: null,
      params: Promise.resolve({ locale: "en" }),
    });
    expect(element).toBeTruthy();
  });
});
