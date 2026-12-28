// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { ListingCreateFlow } from "./listing-create-flow";

const replace = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: null, loading: false }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace }),
}));
vi.mock("../../_lib/listing-class-admin", () => ({
  useCanPickListingProductClass: () => false,
}));
vi.mock("../../../onboarding/_lib/kyc-client", () => ({
  createKycClient: () => ({ getApplication: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  replace.mockReset();
});

describe("ListingCreateFlow signed-out redirect", () => {
  it("shows a sign-in message while redirecting to login", () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages, common: {} }}>
        <ListingCreateFlow locale="en" />
      </NextIntlClientProvider>,
    );

    const panel = screen.getByTestId("listing-create-sign-in-redirect");
    expect(panel).toBeVisible();
    expect(panel).toHaveTextContent(vendorMessages.listings.new.signInRedirect);
    expect(replace).toHaveBeenCalledWith("/en/login");
  });
});
