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
  it("renders cover band, new-shop tag, and view-shop affordance", () => {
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
          },
        ]}
        labels={labels}
      />,
    );

    expect(screen.getByRole("link", { name: "Demo Shop. View shop" }).getAttribute("href")).toBe(
      "/en/v/demo-shop",
    );
    expect(screen.getByText("New shop")).toBeInTheDocument();
    expect(screen.getByText("Lusaka · near Arcades")).toBeInTheDocument();
    expect(screen.getByText("View shop")).toBeInTheDocument();
  });
});
