import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { CATEGORY_WEIGHT_GRAMS_RANGES } from "../../../_lib/category-weight-ranges";

import { ListingEditForm } from "./listing-edit-form";

const PAPER = CATEGORY_WEIGHT_GRAMS_RANGES.find((row) => row.slug === "paper-notebooks")!;
const PHONES = CATEGORY_WEIGHT_GRAMS_RANGES.find((row) => row.slug === "mobile-phones")!;
const PAPER_CATEGORY_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7";
const PHONES_CATEGORY_ID = "a3bb189e-8bf9-3888-9912-ace4e6543002";

const mocks = vi.hoisted(() => ({
  translate: Object.assign(
    (key: string, values?: Record<string, string>) => {
      if (key === "listings.manage.edit.weightLooksLight") {
        return `${values?.weight} looks light for this kind of product. Please check it.`;
      }
      if (key === "listings.manage.edit.weightLooksHeavy") {
        return `${values?.weight} looks heavy for this kind of product. Please check it.`;
      }
      return key;
    },
    { raw: () => ({}) },
  ),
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
  getCanonicalPreview: vi.fn(),
}));
vi.mock("next-intl", () => ({ useTranslations: () => mocks.translate }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mocks.session, loading: false }),
}));
vi.mock("../_lib/manage-client", () => ({
  createManageClient: () => mocks.client,
}));
vi.mock("../../../new/_lib/listing-client", () => ({
  createListingClient: () => ({
    getCanonicalPreview: mocks.getCanonicalPreview,
  }),
}));
vi.mock("../../../_components/image-manager", () => ({
  ImageManager: () => null,
}));

const baseListing = {
  id: "listing",
  title: "Paper",
  product_id: "product",
  price_ngwee: 12000,
  compare_at_ngwee: null,
  product_class: "A",
  sale_unit: "each" as const,
  unit_step_milli: 1000,
  min_steps: 1,
  condition: "new" as const,
  fulfilment_mode: "stocked" as const,
  stock_mode: "tracked" as const,
  stock_qty: 10,
  wholesale: false,
  moq: 1,
  price_tiers: null,
  returnable: false,
  return_window_hours: null,
  status: "active",
  images: [],
  free_delivery: false,
  weight_grams: null,
};

beforeEach(() => {
  mocks.getCanonicalPreview.mockResolvedValue({
    category_id: PAPER_CATEGORY_ID,
    category_slug: PAPER.slug,
    category_name: "Paper & Notebooks",
  });
  mocks.client.getListing.mockResolvedValue(baseListing);
  mocks.client.getStock.mockResolvedValue({
    listing_id: baseListing.id,
    stock_mode: "tracked",
    stock_qty: 10,
    branch_tracked: false,
    branches: [],
  });
  mocks.client.updateListing.mockResolvedValue({ listing: baseListing });
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

async function renderForm() {
  render(<ListingEditForm locale="en" listingId="listing" />);
  await screen.findByTestId("listing-weight-grams");
}

it("shows a soft warning when weight is too light for the category", async () => {
  await renderForm();
  fireEvent.change(screen.getByTestId("listing-weight-grams"), { target: { value: "100" } });
  const warning = await screen.findByTestId("listing-weight-warning");
  expect(warning.textContent).toContain("100 g looks light");
  expect(warning.getAttribute("role")).toBe("status");
  expect(warning.getAttribute("aria-live")).toBe("polite");
});

it("shows a soft warning when weight is too heavy for the category", async () => {
  mocks.getCanonicalPreview.mockResolvedValue({
    category_id: PHONES_CATEGORY_ID,
    category_slug: PHONES.slug,
    category_name: "Mobile Phones",
  });
  await renderForm();
  fireEvent.change(screen.getByTestId("listing-weight-grams"), { target: { value: "5000" } });
  expect((await screen.findByTestId("listing-weight-warning")).textContent).toContain(
    "5,000 g looks heavy",
  );
});

it("does not warn for a normal weight", async () => {
  await renderForm();
  fireEvent.change(screen.getByTestId("listing-weight-grams"), { target: { value: "2500" } });
  await waitFor(() => expect(screen.queryByTestId("listing-weight-warning")).toBeNull());
});

it("does not warn when the listing has no resolved category", async () => {
  mocks.getCanonicalPreview.mockRejectedValue(new Error("missing"));
  await renderForm();
  fireEvent.change(screen.getByTestId("listing-weight-grams"), { target: { value: "100" } });
  await waitFor(() => expect(screen.queryByTestId("listing-weight-warning")).toBeNull());
});

it("still saves when a weight warning is visible", async () => {
  await renderForm();
  fireEvent.change(screen.getByTestId("listing-weight-grams"), { target: { value: "100" } });
  await screen.findByTestId("listing-weight-warning");
  fireEvent.click(screen.getByRole("button", { name: "listings.manage.edit.save" }));
  await waitFor(() => expect(mocks.client.updateListing).toHaveBeenCalled());
  const payload = mocks.client.updateListing.mock.calls[0]?.[1];
  expect(payload.weight_grams).toBe(100);
});
