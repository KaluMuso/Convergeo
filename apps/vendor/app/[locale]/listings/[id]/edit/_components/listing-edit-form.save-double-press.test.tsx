// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ListingEditForm } from "./listing-edit-form";

const mocks = vi.hoisted(() => ({
  translate: Object.assign((key: string) => key, { raw: () => ({}) }),
  session: { access_token: "test-token", user: { id: "owner" } },
  client: {
    getListing: vi.fn(),
    getStock: vi.fn(),
    updateListing: vi.fn(),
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

vi.mock("next-intl", () => ({ useTranslations: () => mocks.translate }));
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
vi.mock("../../../new/_lib/listing-client", () => ({
  createListingClient: () => ({ getCanonicalPreview: vi.fn().mockRejectedValue(new Error("n/a")) }),
}));

const listing = {
  id: "listing",
  title: "Sample lamp",
  product_id: null,
  price_ngwee: 12_000,
  compare_at_ngwee: null,
  product_class: "A",
  sale_unit: "each",
  unit_step_milli: 1000,
  min_steps: 1,
  condition: "new",
  fulfilment_mode: "stocked",
  fulfilment_options: ["lusaka_delivery"],
  stock_mode: "tracked",
  stock_qty: 10,
  wholesale: false,
  moq: 1,
  price_tiers: [],
  returnable: false,
  return_window_hours: null,
  free_delivery: false,
  weight_grams: 500,
  status: "active",
  images: [{ cloudinary_public_id: "img/1", position: 0 }],
};

beforeEach(() => {
  mocks.client.getListing.mockResolvedValue(listing);
  mocks.client.getStock.mockResolvedValue({
    listing_id: listing.id,
    branch_tracked: false,
    stock_qty: 10,
    stock_mode: "tracked",
    sale_unit: "each",
    unit_step_milli: 1000,
    branches: [],
    has_active_location: true,
  });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ListingEditForm save button", () => {
  it("sends only one save when save is double-pressed", async () => {
    let resolve!: () => void;
    mocks.client.updateListing.mockImplementation(
      () =>
        new Promise((res) => {
          resolve = () => res({ listing, cart_revalidation: { has_changes: false } });
        }),
    );
    render(<ListingEditForm locale="en" listingId="listing" />);
    const save = await screen.findByTestId("listing-edit-save");
    fireEvent.click(save);
    fireEvent.click(save);
    await waitFor(() => expect(mocks.client.updateListing).toHaveBeenCalledTimes(1));
    expect(save).toHaveAttribute("aria-disabled", "true");
    expect(save).not.toBeDisabled();
    resolve();
    await waitFor(() => expect(save).not.toHaveAttribute("aria-disabled", "true"));
  });
});
