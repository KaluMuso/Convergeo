// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("./home-stream-client-lazy", () => ({
  HomeStreamClient: () => <div data-testid="home-stream-client" />,
}));

vi.mock("../plp/listing-grid", () => ({
  ListingGrid: () => <div data-testid="listing-grid" />,
}));

vi.mock("../../../(marketing)/sell/_components/vendor-app", () => ({
  getVendorSignupUrl: () => null,
}));

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
}));

const { fetchJson } = vi.hoisted(() => ({
  fetchJson: vi.fn(),
}));

vi.mock("../../../../../lib/fetch-json", () => ({
  fetchJson,
}));

import { HomeListingStream, loadHomeStreamFirstPage } from "./home-stream";

afterEach(() => {
  cleanup();
  fetchJson.mockReset();
});

const cardLabels = {
  vendor: "By {vendor}",
  noReviews: "No reviews",
  reviewCount: "({count})",
  quickAdd: "Add",
  wishlist: "Save",
  outOfStock: "Out of stock",
} as const;

const labels = {
  title: "Popular now",
  fallbackTitle: "New on Convergeo",
  loadMore: "Load more",
  loading: "Loading…",
  moreLoaded: "{count} more items loaded.",
  endOfResults: "You're all caught up",
  loadError: "Couldn't load more right now.",
  retry: "Try again",
  unavailableTitle: "Products unavailable",
  unavailableBody: "We could not load these products right now.",
  unavailableRetry: "Try again",
  empty: {
    title: "No products listed yet",
    body: "Browse categories or check back later.",
    cta: "Sell on Convergeo",
  },
};

describe("loadHomeStreamFirstPage", () => {
  it("returns error when the API fetch fails", async () => {
    fetchJson.mockRejectedValue(new Error("down"));
    await expect(loadHomeStreamFirstPage()).resolves.toEqual({
      status: "error",
    });
  });

  it("returns ok with a normalised page on success", async () => {
    fetchJson.mockResolvedValue({ items: [{ id: "a" }], next_cursor: "c1" });
    await expect(loadHomeStreamFirstPage()).resolves.toEqual({
      status: "ok",
      page: { items: [{ id: "a" }], next_cursor: "c1" },
    });
  });
});

describe("HomeListingStream", () => {
  it("shows retry when the stream failed to load instead of leaving a gap", () => {
    render(
      <HomeListingStream
        stream={{ status: "error" }}
        sectionListingIds={[]}
        locale="en"
        cardLabels={cardLabels}
        labels={labels}
      />,
    );
    expect(screen.getByTestId("home-stream-unavailable")).toBeInTheDocument();
    expect(screen.getByText("New on Convergeo")).toBeInTheDocument();
    expect(screen.getByText("Products unavailable")).toBeInTheDocument();
    expect(screen.getByTestId("home-stream-unavailable-retry")).toHaveAttribute("href", "/en");
  });

  it("hides the whole section when the catalogue is truly empty", () => {
    const { container } = render(
      <HomeListingStream
        stream={{ status: "ok", page: { items: [], next_cursor: null } }}
        sectionListingIds={[]}
        locale="en"
        cardLabels={cardLabels}
        labels={labels}
      />,
    );

    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByText("Popular now")).not.toBeInTheDocument();
  });

  it("renders nothing when every item was already shown above", () => {
    const { container } = render(
      <HomeListingStream
        stream={{
          status: "ok",
          page: { items: [{ id: "dup" } as never], next_cursor: null },
        }}
        sectionListingIds={["dup"]}
        locale="en"
        cardLabels={cardLabels}
        labels={labels}
      />,
    );
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByTestId("home-stream-empty")).not.toBeInTheDocument();
  });

  it.each([3, 4])("only calls four distinct available products popular (%i shown)", (count) => {
    const items = Array.from({ length: count }, (_, i) => ({
      id: String(i),
      product_slug: String(i),
      in_stock: true,
      image_public_id: null,
      title: "Phone",
      vendor_name: "Shop",
      price_ngwee: 100,
      condition: "new",
      rating: 0,
      review_count: 0,
      distance_m: null,
    }));
    render(
      <HomeListingStream
        stream={{ status: "ok", page: { items, next_cursor: null } }}
        sectionListingIds={[]}
        locale="en"
        cardLabels={cardLabels}
        labels={labels}
      />,
    );
    expect(screen.getByRole("heading")).toHaveTextContent(
      count === 4 ? "Popular now" : "New on Convergeo",
    );
  });

  it("keeps the client stream when a next cursor remains", () => {
    render(
      <HomeListingStream
        stream={{ status: "ok", page: { items: [], next_cursor: "c1" } }}
        sectionListingIds={[]}
        locale="en"
        cardLabels={cardLabels}
        labels={labels}
      />,
    );

    expect(screen.getByTestId("home-stream-client")).toBeInTheDocument();
    expect(screen.queryByTestId("home-stream-empty")).not.toBeInTheDocument();
  });
});
