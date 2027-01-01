// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_PILOT_HIDE_CONFIG } from "../../../../../lib/pilot-hide-config";
import { PilotHideProvider } from "../../../../../lib/pilot-hide-context";
import { listWishlistEntries } from "../../../../../lib/wishlist-local";
import { resetLocalWishlistStoreForTests } from "../plp/use-local-wishlist";

import {
  ResultsTabs,
  SearchProductCard,
  type ResultsTabsLabels,
  type SearchHit,
} from "./results-tabs";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const LABELS: ResultsTabsLabels = {
  loadMore: "Load more",
  loading: "Loading…",
  moreLoaded: "More loaded",
  endOfResults: "End of results",
  loadError: "Could not load",
  retry: "Retry",
  ariaLabel: "Search results",
  all: "All",
  products: "Products",
  services: "Services",
  events: "Events",
  vendors: "Vendors",
  count: "{count}",
  resultsCount: "{count} results",
  degraded: "Some results may be missing",
  priceFrom: "from {price}",
  category: "in {category}",
  distanceAway: "{km} km away",
  openNow: "Open now",
  closedNow: "Closed",
  marketplaceListing: "Marketplace listing",
  productGridAria: "Products",
  wishlist: "Add to wishlist",
  wishlistRemove: "Remove from wishlist",
  mediaEmpty: "No image",
  noReviews: "No reviews yet",
  reviewCount: "({count})",
};

const baseHit: SearchHit = {
  id: "sd-1",
  entity_kind: "product",
  entity_id: "e1000000-0000-4000-8000-000000000001",
  title: "Synthetic multiseller product A",
  body: null,
  category_path: null,
  price_min_ngwee: null,
  price_max_ngwee: null,
  lat: null,
  lng: null,
  locale_terms: null,
  boost_signals: {},
  rrf_score: 1,
  slug: "stg-rv-20260719-product-a",
};

/**
 * RC-4 regression coverage (E2E run #52, PR-F2): search_upsert_product()
 * used to hardcode price_min_ngwee/price_max_ngwee = NULL for every
 * product, and this card coerced that NULL to 0 (`?? 0`), rendering a
 * fabricated "K0.00" for a real, priced, multi-vendor product. The DB fix
 * (20260827020000_search_product_price_projection.sql) makes the migration
 * populate real prices for a product with eligible listings; this covers
 * the client mapping so a genuinely priceless hit (no eligible listing at
 * all) still never displays K0.00 either.
 */
describe("SearchProductCard price mapping", () => {
  beforeEach(() => {
    resetLocalWishlistStoreForTests();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllEnvs();
    resetLocalWishlistStoreForTests();
  });

  it("renders no price line — never K0.00 — when both price fields are null", () => {
    render(<SearchProductCard hit={baseHit} locale="en" labels={LABELS} />);
    expect(screen.queryByTestId("price-block")).not.toBeInTheDocument();
    expect(screen.queryByText(/K0\.00/)).not.toBeInTheDocument();
    expect(screen.getByText("Synthetic multiseller product A")).toBeInTheDocument();
  });

  it("renders the listing image from the API's image_public_id (no placeholder)", () => {
    vi.stubEnv("NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME", "demo");
    const { container } = render(
      <SearchProductCard
        hit={{ ...baseHit, image_public_id: "vergeo5/listings/abc123" }}
        locale="en"
        labels={LABELS}
      />,
    );
    const img = container.querySelector("img");
    expect(img).not.toBeNull();
    expect(img?.getAttribute("src") ?? "").toContain("abc123");
    expect(screen.queryByText(LABELS.mediaEmpty)).not.toBeInTheDocument();
  });

  it("renders the real price when price_min_ngwee is populated (the confirmed defect case)", () => {
    render(
      <SearchProductCard
        hit={{ ...baseHit, price_min_ngwee: 12500, price_max_ngwee: 14900 }}
        locale="en"
        labels={LABELS}
      />,
    );
    expect(screen.getByText("K125.00")).toBeInTheDocument();
    expect(screen.queryByText(/K0\.00/)).not.toBeInTheDocument();
  });

  it("falls back to price_max_ngwee when price_min_ngwee is absent", () => {
    render(
      <SearchProductCard
        hit={{ ...baseHit, price_min_ngwee: null, price_max_ngwee: 14900 }}
        locale="en"
        labels={LABELS}
      />,
    );
    expect(screen.getByText("K149.00")).toBeInTheDocument();
  });
});

describe("ResultsTabs listing hits", () => {
  afterEach(() => {
    cleanup();
  });

  function renderHits(results: SearchHit[]) {
    render(
      <ResultsTabs
        locale="en"
        query="paper"
        activeKind="all"
        page={1}
        response={{
          query: "paper",
          expanded_query: "paper",
          page: 1,
          page_size: 20,
          total: results.length,
          results,
          degraded: false,
        }}
        tabCounts={{ all: 1, products: 1, services: 0, events: 0, vendors: 0 }}
        labels={LABELS}
        apiBaseUrl="http://api.test"
      />,
    );
  }

  it("shows a listing of a catalogue product as a product card", () => {
    renderHits([{ ...baseHit, entity_kind: "listing" }]);
    expect(screen.getByTestId("search-product-card")).toBeInTheDocument();
    expect(screen.queryByTestId("search-result-row")).not.toBeInTheDocument();
  });

  it("keeps a standalone listing as a row", () => {
    renderHits([{ ...baseHit, entity_kind: "listing", slug: null }]);
    expect(screen.getByTestId("search-result-row")).toBeInTheDocument();
    expect(screen.queryByTestId("search-product-card")).not.toBeInTheDocument();
  });
  it("names the category from the category tree, not the raw slug", () => {
    render(
      <SearchProductCard
        hit={{ ...baseHit, category_path: "office-stationery/paper-notebooks" }}
        locale="en"
        labels={{
          ...LABELS,
          categoryNames: { "office-stationery/paper-notebooks": "Paper & Notebooks" },
        }}
      />,
    );
    expect(screen.getByText("Paper & Notebooks")).toBeInTheDocument();
    expect(screen.queryByText("paper notebooks")).not.toBeInTheDocument();
  });

  it("capitalises the slug when the category is not in the tree", () => {
    render(
      <SearchProductCard
        hit={{ ...baseHit, category_path: "office-stationery/paper-notebooks" }}
        locale="en"
        labels={LABELS}
      />,
    );
    expect(screen.getByText("Paper notebooks")).toBeInTheDocument();
  });

  it("does not show Closed on a product card, only on a shop", () => {
    renderHits([{ ...baseHit, is_open_now: false }]);
    expect(screen.queryByText("Closed")).not.toBeInTheDocument();
    cleanup();
    renderHits([
      {
        ...baseHit,
        entity_kind: "vendor",
        slug: null,
        is_open_now: false,
      },
    ]);
    expect(screen.getByText("Closed")).toBeInTheDocument();
  });
});

it("hides the search heart until enabled and saves the product ID, not the search ID", () => {
  const card = (wishlist: boolean) => (
    <PilotHideProvider value={{ ...DEFAULT_PILOT_HIDE_CONFIG, wishlist }}>
      <SearchProductCard hit={baseHit} locale="en" labels={LABELS} />
    </PilotHideProvider>
  );
  const view = render(card(false));
  expect(screen.queryByTestId("product-card-wishlist")).toBeNull();
  view.rerender(card(true));
  fireEvent.click(screen.getByTestId("product-card-wishlist"));
  expect(listWishlistEntries()[0]).toMatchObject({
    slug: baseHit.slug,
    productId: baseHit.entity_id,
  });
  view.unmount();
  localStorage.clear();
  resetLocalWishlistStoreForTests();
});
