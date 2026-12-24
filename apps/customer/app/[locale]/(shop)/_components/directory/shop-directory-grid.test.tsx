// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ShopDirectoryGrid } from "./shop-directory-grid";

const labels = {
  viewShop: "View shop",
  newShop: "New shop",
  foundingShop: "Founding shop",
  formatNear: (landmark: string) => `Lusaka · near ${landmark}`,
  defaultLocation: "Zambia",
  verified: "Verified",
  preferred: "Preferred shop",
  categoryLabels: { electronics: "Electronics" },
};

describe("ShopDirectoryGrid", () => {
  it("renders a compact card: badge, area and product count, one button", () => {
    render(
      <ShopDirectoryGrid
        locale="en"
        vendors={[
          {
            id: "1",
            slug: "demo-shop",
            displayName: "Demo Shop",
            logoUrl: null,
            coverUrl: null,
            preferredBadge: false,
            verified: true,
            landmark: "Arcades",
            categories: ["electronics"],
            ratingCount: 0,
            productCountLabel: "1 product",
          },
        ]}
        labels={labels}
      />,
    );

    expect(screen.getByRole("link", { name: "Demo Shop. View shop" }).getAttribute("href")).toBe(
      "/en/v/demo-shop",
    );
    expect(screen.getByTestId("vendor-card-trust")).toHaveTextContent("Verified");
    expect(screen.getByTestId("vendor-card-meta")).toHaveTextContent(
      "Lusaka · near Arcades · 1 product",
    );
    expect(screen.getByText("View shop")).toBeInTheDocument();
    expect(screen.queryByTestId("vendor-stats")).toBeNull();
  });
});
