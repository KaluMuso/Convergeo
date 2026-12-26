// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { ListingCreateFlow } from "./listing-create-flow";

const mocks = vi.hoisted(() => ({ canPickClass: false }));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }) }));
vi.mock("../../_lib/listing-class-admin", () => ({
  useCanPickListingProductClass: () => mocks.canPickClass,
}));
vi.mock("../../../onboarding/_lib/kyc-client", () => ({
  createKycClient: () => ({
    getApplication: () => Promise.resolve({ kyc_tier: 1, kyc_status: "approved" }),
  }),
}));

async function renderFlow() {
  render(
    <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages, common: {} }}>
      <ListingCreateFlow locale="en" />
    </NextIntlClientProvider>,
  );
  await screen.findByRole("tablist");
}

afterEach(() => {
  cleanup();
  mocks.canPickClass = false;
});

describe("ListingCreateFlow tabs", () => {
  it("does not show the One-off item tab to a normal shop", async () => {
    await renderFlow();
    expect(
      screen.queryByRole("tab", { name: vendorMessages.listings.tabs.quickList }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: vendorMessages.listings.tabs.attach })).toBeVisible();
  });

  it("still shows it to staff who can pick a product class", async () => {
    mocks.canPickClass = true;
    await renderFlow();
    expect(
      screen.getByRole("tab", { name: vendorMessages.listings.tabs.quickList }),
    ).toBeInTheDocument();
  });
});
