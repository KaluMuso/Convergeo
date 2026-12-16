import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@vergeo/config";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ListingEditForm } from "./listing-edit-form";

const mocks = vi.hoisted(() => ({
  translate: Object.assign((key: string) => key, { raw: () => ({}) }),
  session: { access_token: "test-token", user: { id: "owner" } },
  push: vi.fn(),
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
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: mocks.push }) }));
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
  id: "listing",
  title: "Rice",
  product_id: "product",
  price_ngwee: 12000,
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
  mocks.client.deleteListing.mockResolvedValue({
    status: "removed",
    paused_instead: false,
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("shows a readable listing-limit message when publish/save hits the cap", async () => {
  mocks.client.updateListing.mockRejectedValue(
    new ApiError("listing_cap_exceeded", "Vendor listing limit reached", {
      status: 403,
      details: { message_key: "vendor.caps.listing_limit" },
    }),
  );
  render(<ListingEditForm locale="en" listingId="listing" />);
  await screen.findByRole("button", { name: "listings.manage.edit.save" });
  fireEvent.click(screen.getByRole("button", { name: "listings.manage.edit.save" }));
  await waitFor(() => {
    expect(screen.getByRole("alert").textContent).toContain("plans.limitReachedShort");
  });
  expect(screen.getByRole("alert").textContent).not.toContain("vendor.caps.listing_limit");
});

it("asks for confirmation before deleting a listing", async () => {
  const user = userEvent.setup();
  render(<ListingEditForm locale="en" listingId="listing" />);
  await screen.findByRole("button", { name: "listings.manage.edit.delete" });
  await user.click(screen.getByRole("button", { name: "listings.manage.edit.delete" }));
  expect(screen.getByTestId("listing-delete-confirm-cancel")).toBeTruthy();
  expect(mocks.client.deleteListing).not.toHaveBeenCalled();
  await user.click(screen.getByTestId("listing-delete-confirm-cancel"));
  await waitFor(() => {
    expect(screen.queryByTestId("listing-delete-confirm-cancel")).toBeNull();
  });
  expect(mocks.client.deleteListing).not.toHaveBeenCalled();

  await user.click(screen.getByRole("button", { name: "listings.manage.edit.delete" }));
  await user.click(screen.getByTestId("listing-delete-confirm-confirm"));
  await waitFor(() => expect(mocks.client.deleteListing).toHaveBeenCalledWith("listing"));
});

it("keeps stored fulfilment options the form does not offer when saving", async () => {
  mocks.client.getListing.mockResolvedValue({
    ...listing,
    fulfilment_options: ["pickup_nationwide", "lusaka_delivery"],
  });
  render(<ListingEditForm locale="en" listingId="listing" />);
  await screen.findByRole("button", { name: "listings.manage.edit.save" });
  fireEvent.click(screen.getByRole("button", { name: "listings.manage.edit.save" }));
  await waitFor(() => expect(mocks.client.updateListing).toHaveBeenCalled());
  const body = mocks.client.updateListing.mock.calls[0]?.[1] as { fulfilment_options: string[] };
  expect(new Set(body.fulfilment_options)).toEqual(
    new Set(["lusaka_delivery", "pickup_nationwide"]),
  );
});

it("does not drop a shop-pickup-only listing's option while pickup is hidden", async () => {
  mocks.client.getListing.mockResolvedValue({ ...listing, fulfilment_options: ["pickup_shop"] });
  render(<ListingEditForm locale="en" listingId="listing" />);
  await screen.findByRole("button", { name: "listings.manage.edit.save" });
  fireEvent.click(screen.getByRole("button", { name: "listings.manage.edit.save" }));
  await waitFor(() => expect(mocks.client.updateListing).toHaveBeenCalled());
  const body = mocks.client.updateListing.mock.calls[0]?.[1] as { fulfilment_options: string[] };
  expect(body.fulfilment_options).toContain("pickup_shop");
});
