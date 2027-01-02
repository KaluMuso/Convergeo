// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../../packages/i18n/messages/en/vendor.json";

import { ListingEditForm } from "./listing-edit-form";

const mocks = vi.hoisted(() => ({
  session: { access_token: "test-token", user: { id: "owner" } },
  client: {
    getListing: vi.fn(),
    getStock: vi.fn(),
    updateListing: vi.fn(),
    deleteListing: vi.fn(),
    getVariants: vi.fn((listingId: string) =>
      Promise.resolve({
        listing_id: listingId,
        listing_price_ngwee: 0,
        stock_mode: "tracked",
        groups: [],
        variants: [],
      }),
    ),
    replaceVariants: vi.fn(),
  },
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mocks.session, loading: false }),
}));
vi.mock("../_lib/manage-client", () => ({
  createManageClient: () => mocks.client,
}));
vi.mock("../../../_components/image-manager", () => ({
  ImageManager: () => null,
}));

const pendingModerationListing = {
  id: "listing-synthetic",
  title: "Synthetic phone listing",
  product_id: "product-synthetic",
  product_status: "pending_moderation",
  price_ngwee: 50_000,
  compare_at_ngwee: null,
  product_class: "A",
  sale_unit: "each",
  unit_step_milli: 1000,
  min_steps: 1,
  condition: "new",
  fulfilment_mode: "stocked",
  stock_mode: "tracked",
  stock_qty: 2,
  wholesale: false,
  moq: 1,
  price_tiers: null,
  returnable: false,
  return_window_hours: null,
  status: "active",
  images: [{ id: "img-1", url: "https://example.com/x.jpg", sort_order: 0 }],
};

beforeEach(() => {
  mocks.client.getListing.mockResolvedValue(pendingModerationListing);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ListingEditForm product approval state", () => {
  it("shows in-review guidance when the catalogue product is still waiting for approval", async () => {
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor: vendorMessages, common: {} }}>
        <ListingEditForm locale="en" listingId="listing-synthetic" />
      </NextIntlClientProvider>,
    );
    await screen.findByRole("heading", { name: vendorMessages.listings.manage.edit.title });
    expect(
      screen.getAllByText(/in review: buyers see it once convergeo approves/i).length,
    ).toBeGreaterThan(0);
    expect(screen.queryByText(/^Buyers can see and order this$/i)).not.toBeInTheDocument();
  });
});
