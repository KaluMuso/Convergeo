// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SearchProductCard, type ResultsTabsLabels, type SearchHit } from "./results-tabs";

const status = vi.hoisted(() => ({ pending: false }));

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children?: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
  useLinkStatus: () => status,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const hit = {
  id: "sd-1",
  entity_kind: "product",
  entity_id: "e1000000-0000-4000-8000-000000000001",
  title: "Synthetic product",
  body: null,
  category_path: null,
  price_min_ngwee: 5000,
  price_max_ngwee: 5000,
  lat: null,
  lng: null,
  locale_terms: null,
  boost_signals: {},
  rrf_score: 1,
  slug: "synthetic-product",
} as SearchHit;

const labels = {
  priceFrom: "from {price}",
  category: "in {category}",
  marketplaceListing: "Marketplace listing",
  noReviews: "No reviews yet",
  reviewCount: "({count})",
  wishlist: "Add to wishlist",
  wishlistRemove: "Remove from wishlist",
  mediaEmpty: "No image",
  distanceAway: "{km} km away",
  openNow: "Open now",
  closedNow: "Closed",
} as unknown as ResultsTabsLabels;

afterEach(() => {
  cleanup();
  status.pending = false;
});

describe("search result card while the product opens", () => {
  it("marks the card link as pending and shows the top bar after a tap", () => {
    status.pending = true;
    render(<SearchProductCard hit={hit} locale="en" labels={labels} />);
    const link = screen.getByTestId("search-product-card-link");
    expect(link.querySelector("[data-link-pending]")).not.toBeNull();
    expect(screen.getByTestId("card-link-pending")).toBeInTheDocument();
    expect(screen.getByTestId("search-product-card").className).toContain(
      "has-[[data-link-pending]]:opacity-60",
    );
  });

  it("shows nothing extra while idle", () => {
    render(<SearchProductCard hit={hit} locale="en" labels={labels} />);
    expect(screen.queryByTestId("card-link-pending")).toBeNull();
  });
});
