import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next-intl", () => ({
  useTranslations: () => {
    const t = (key: string) => key;
    t.raw = (key: string) => key;
    return t;
  },
}));

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

import { SuppliesListingCard } from "./supplies-listing-card";

const labels = {
  moq: "Minimum order: {count}",
  vendor: "Sold by {vendor}",
  noReviews: "No reviews",
  reviewCount: "{count} reviews",
  mediaEmpty: "No image",
};

describe("SuppliesListingCard", () => {
  it("links to product PDP when a slug exists and shows MOQ + tiers", () => {
    render(
      <SuppliesListingCard
        locale="en"
        labels={labels}
        item={{
          id: "listing-1",
          title: "Bulk cups",
          product_slug: "cups-carton",
          vendor_name: "Wholesale Co",
          price_ngwee: 12_000,
          condition: "new",
          in_stock: true,
          image_public_id: null,
          rating: 4,
          review_count: 2,
          moq: 24,
          price_tiers: [{ min_qty: 50, price_ngwee: 10_000 }],
        }}
      />,
    );
    expect(screen.getByRole("link").getAttribute("href")).toBe("/en/p/cups-carton");
    expect(screen.getByText("Minimum order: 24")).toBeTruthy();
    expect(screen.getByTestId("tier-price-ladder")).toBeTruthy();
  });
});
