// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../../packages/i18n/messages/en/vendor.json";

import { ListingEditForm } from "./listing-edit-form";

const mocks = vi.hoisted(() => ({
  translate: Object.assign(
    (key: string) => {
      if (key === "submitErrors.network") return vendorMessages.submitErrors.network;
      if (key === "listings.errors.draftInvalid")
        return vendorMessages.listings.errors.draftInvalid;
      if (key === "listings.manage.errors.saveFailed") return "save failed";
      return key;
    },
    { raw: () => ({}) },
  ),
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

const listing = {
  id: "listing-synthetic",
  title: "Synthetic rice bag",
  product_id: "product-synthetic",
  price_ngwee: 12_000,
  compare_at_ngwee: null,
  product_class: "A",
  sale_unit: "each",
  unit_step_milli: 1000,
  min_steps: 1,
  condition: "new",
  fulfilment_mode: "stocked",
  stock_mode: "tracked",
  stock_qty: 10,
  wholesale: false,
  moq: 1,
  price_tiers: null,
  returnable: false,
  return_window_hours: null,
  status: "active",
  images: [{ id: "img-1", url: "https://example.com/x.jpg", sort_order: 0 }],
};

beforeEach(() => {
  mocks.client.getListing.mockResolvedValue(listing);
  mocks.client.getStock.mockResolvedValue({
    ...listing,
    listing_id: listing.id,
    branch_tracked: false,
    branches: [],
  });
  mocks.client.updateListing.mockResolvedValue({ listing });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ListingEditForm save resilience", () => {
  it("keeps a typed price and surfaces a connection message when save fails offline", async () => {
    mocks.client.updateListing.mockRejectedValueOnce(
      new ApiError("network_error", "offline", { status: 0 }),
    );
    render(<ListingEditForm locale="en" listingId="listing-synthetic" />);
    const price = (await screen.findByLabelText("listings.fields.priceLabel")) as HTMLInputElement;
    fireEvent.change(price, { target: { value: "155.50" } });
    fireEvent.click(screen.getByRole("button", { name: "listings.manage.edit.save" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("save failed");
    });
    expect(price.value).toBe("155.50");
    mocks.client.updateListing.mockResolvedValueOnce({
      listing: { ...listing, price_ngwee: 15_550 },
    });
    fireEvent.click(screen.getByRole("button", { name: "listings.manage.edit.save" }));
    await waitFor(() => expect(mocks.client.updateListing).toHaveBeenCalledTimes(2));
  });
});
