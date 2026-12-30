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
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ListingEditForm validation focus", () => {
  it("focuses the price field with aria-invalid when price is invalid", async () => {
    render(<ListingEditForm locale="en" listingId="listing" />);
    const price = await screen.findByLabelText("listings.fields.priceLabel");
    fireEvent.change(price, { target: { value: "not-a-price" } });
    fireEvent.click(screen.getByTestId("listing-edit-save"));
    await waitFor(() => expect(price).toHaveFocus());
    expect(price).toHaveAttribute("aria-invalid", "true");
    expect(price.getAttribute("aria-describedby") ?? "").toContain("-error");
    expect(mocks.client.updateListing).not.toHaveBeenCalled();
  });

  it("focuses weight with aria-invalid when weight is out of range", async () => {
    render(<ListingEditForm locale="en" listingId="listing" />);
    const weight = await screen.findByTestId("listing-weight-grams");
    fireEvent.change(weight, { target: { value: "0" } });
    fireEvent.click(screen.getByTestId("listing-edit-save"));
    await waitFor(() => expect(weight).toHaveFocus());
    expect(weight).toHaveAttribute("aria-invalid", "true");
    expect(weight.getAttribute("aria-describedby") ?? "").toContain("-error");
    expect(mocks.client.updateListing).not.toHaveBeenCalled();
  });

  it("focuses compare-at with aria-invalid when compare-at format is invalid", async () => {
    render(<ListingEditForm locale="en" listingId="listing" />);
    const compareAt = await screen.findByLabelText("listings.manage.edit.compareAtLabel");
    fireEvent.change(compareAt, { target: { value: "bad-compare" } });
    fireEvent.click(screen.getByTestId("listing-edit-save"));
    await waitFor(() => expect(compareAt).toHaveFocus());
    expect(compareAt).toHaveAttribute("aria-invalid", "true");
    expect(compareAt.getAttribute("aria-describedby") ?? "").toContain("-error");
    expect(mocks.client.updateListing).not.toHaveBeenCalled();
  });

  it("focuses compare-at when compare-at is not higher than price", async () => {
    render(<ListingEditForm locale="en" listingId="listing" />);
    const compareAt = await screen.findByLabelText("listings.manage.edit.compareAtLabel");
    fireEvent.change(compareAt, { target: { value: "50.00" } });
    fireEvent.click(screen.getByTestId("listing-edit-save"));
    await waitFor(() => expect(compareAt).toHaveFocus());
    expect(compareAt).toHaveAttribute("aria-invalid", "true");
    expect(mocks.client.updateListing).not.toHaveBeenCalled();
  });

  it("focuses return window with aria-invalid when returns are on but window is empty", async () => {
    render(<ListingEditForm locale="en" listingId="listing" />);
    const toggle = await screen.findByLabelText("listings.manage.edit.returnableLabel");
    fireEvent.click(toggle);
    const returnWindow = await screen.findByLabelText("listings.manage.edit.returnWindowLabel");
    fireEvent.click(screen.getByTestId("listing-edit-save"));
    await waitFor(() => expect(returnWindow).toHaveFocus());
    expect(returnWindow).toHaveAttribute("aria-invalid", "true");
    expect(returnWindow.getAttribute("aria-describedby") ?? "").toContain("-error");
    expect(mocks.client.updateListing).not.toHaveBeenCalled();
  });
});
