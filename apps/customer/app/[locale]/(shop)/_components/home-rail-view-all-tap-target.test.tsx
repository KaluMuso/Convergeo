// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { HomeProductRail } from "./home-default";

const railLabels = {
  vendor: "By {vendor}",
  noReviews: "No reviews",
  reviewCount: "({count})",
  quickAdd: "Add",
  wishlist: "Save",
  outOfStock: "Out of stock",
} as const;

const listing = {
  id: "l1",
  title: "Demo phone",
  productSlug: "demo-phone",
  vendorName: "Kabwata Electronics",
  vendorSlug: "kabwata-electronics",
  priceNgwee: 500_000,
  condition: "new" as const,
  inStock: true,
  imagePublicId: null,
  rating: 0,
  reviewCount: 0,
  distanceM: null,
  belowMedian: false,
  deliveryAvailable: true,
  pickupAvailable: true,
};

afterEach(() => {
  cleanup();
});

describe("home rail View all tap target", () => {
  it("keeps at least a 44px tall hit area on the view-all link", () => {
    render(
      <HomeProductRail
        id="home-rail-demo"
        title="New arrivals"
        viewAllHref="/en/c/all"
        viewAllLabel="View all"
        listings={[listing]}
        locale="en"
        labels={railLabels}
      />,
    );

    expect(screen.getByRole("link", { name: "View all" })).toHaveClass("min-h-11");
  });
});
