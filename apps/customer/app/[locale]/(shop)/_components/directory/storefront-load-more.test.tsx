// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../plp/listing-grid", () => ({
  ListingGrid: ({ listings }: { listings: Array<{ id: string; title: string }> }) => (
    <ul data-testid="grid">
      {listings.map((l) => (
        <li key={l.id}>{l.title}</li>
      ))}
    </ul>
  ),
}));

import {
  StorefrontProducts,
  STOREFRONT_PAGE_SIZE,
  type StorefrontListing,
} from "./storefront-products";

beforeEach(() => {
  window.sessionStorage.clear();
  window.history.replaceState(null, "");
});
afterEach(cleanup);

const make = (count: number): StorefrontListing[] =>
  Array.from({ length: count }, (_, i) => ({
    id: `l${i}`,
    title: `Item ${i}`,
    productSlug: `item-${i}`,
    vendorName: "Shop",
    priceNgwee: 1000,
    condition: "new",
    inStock: true,
    imagePublicId: null,
    rating: 0,
    reviewCount: 0,
    distanceM: null,
    belowMedian: false,
    deliveryAvailable: false,
    pickupAvailable: false,
  }));

/** Saving a place loads on first use; wait until it has landed before leaving the page. */
const placeSaved = (suffix = "") =>
  waitFor(() =>
    expect(
      Object.keys(window.sessionStorage).some((k) =>
        suffix ? k.endsWith(suffix) : /^vg:pl:[^:]+$/.test(k),
      ),
    ).toBe(true),
  );

const loadLabels = {
  loadMore: "Load more",
  loading: "Loading…",
  moreLoaded: "{count} more products loaded.",
  endOfResults: "That is every product.",
  loadError: "Could not load more.",
  retry: "Try again",
};

const render_ = (count: number) =>
  render(
    <StorefrontProducts
      locale="en"
      listings={make(count)}
      gridLabels={{} as never}
      labels={{ search: "Search", all: "All", noMatches: "None" }}
      loadLabels={loadLabels}
    />,
  );

describe("StorefrontProducts load more", () => {
  it("looks finished with one product: no button, no end line", () => {
    render_(1);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
    expect(screen.queryByText("That is every product.")).not.toBeInTheDocument();
  });

  it("shows one page, then the rest on Load more, then a clear end", async () => {
    render_(STOREFRONT_PAGE_SIZE + 5);
    expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE);

    await userEvent.setup().click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() =>
      expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE + 5),
    );
    expect(screen.getByText("That is every product.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("starts from the first page again after the search text changes", async () => {
    const user = userEvent.setup();
    render_(STOREFRONT_PAGE_SIZE + 5);
    await user.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() =>
      expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE + 5),
    );
    await user.type(screen.getByRole("searchbox"), "Item 1");
    // Item 1, Item 10 to Item 19 = 11 matches, all on the first page.
    await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(11));
  });

  it("keeps the loaded products after Back", async () => {
    const user = userEvent.setup();
    const view = render_(STOREFRONT_PAGE_SIZE + 5);
    await user.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() =>
      expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE + 5),
    );
    await placeSaved();
    view.unmount();
    render_(STOREFRONT_PAGE_SIZE + 5);
    expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE + 5);
  });

  it("keeps the search text after Back", async () => {
    const user = userEvent.setup();
    const view = render_(STOREFRONT_PAGE_SIZE + 5);
    await user.type(screen.getByRole("searchbox"), "Item 1");
    await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(11));
    await placeSaved(":f");
    view.unmount();
    render_(STOREFRONT_PAGE_SIZE + 5);
    await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(11));
    expect(screen.getByRole("searchbox")).toHaveValue("Item 1");
  });

  it("still keeps loaded products on Back after tapping the active All chip", async () => {
    const user = userEvent.setup();
    const listings = make(STOREFRONT_PAGE_SIZE + 5).map((l, i) => ({
      ...l,
      categorySlug: i % 2 ? "a" : "b",
      categoryName: i % 2 ? "A" : "B",
    }));
    const ui = (
      <StorefrontProducts
        locale="en"
        listings={listings}
        gridLabels={{} as never}
        labels={{ search: "Search", all: "All", noMatches: "None" }}
        loadLabels={loadLabels}
      />
    );
    const view = render(ui);
    await user.click(screen.getByRole("button", { name: "All" }));
    await user.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() =>
      expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE + 5),
    );
    await placeSaved();
    view.unmount();
    render(ui);
    expect(screen.getAllByRole("listitem")).toHaveLength(STOREFRONT_PAGE_SIZE + 5);
  });
});
