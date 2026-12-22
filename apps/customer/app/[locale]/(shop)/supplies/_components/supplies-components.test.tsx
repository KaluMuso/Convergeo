// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SupplyCard } from "./supply-card";
import { TierTable } from "./tier-table";

import type { SupplyItem } from "../_lib/supplies-api";

afterEach(() => {
  cleanup();
});

const item: SupplyItem = {
  id: "11111111-1111-1111-1111-111111111111",
  title: "Copy paper, carton of 5 reams",
  vendor_name: "Acme Stationers",
  vendor_slug: "acme",
  image_public_ids: [],
  moq: 10,
  base_price_ngwee: 50_000,
  best_price_ngwee: 40_000,
  tiers: [
    { min_qty: 20, price_ngwee: 45_000 },
    { min_qty: 50, price_ngwee: 40_000 },
  ],
  sale_unit: "each",
  in_stock: true,
};

const cardLabels = {
  from: (price: string) => `From ${price} each`,
  minOrder: (count: number) => `Minimum order: ${count}`,
  inStock: "In stock",
  outOfStock: "Out of stock",
  soldBy: (vendor: string) => `Sold by ${vendor}`,
};

describe("SupplyCard", () => {
  it("links to the supply in the current locale and shows the best tier price and minimum", () => {
    render(
      <ul>
        <SupplyCard locale="en" item={item} labels={cardLabels} />
      </ul>,
    );
    const link = screen.getByRole("link");
    expect(link.getAttribute("href")).toBe(`/en/supplies/${item.id}`);
    expect(within(link).getByText("Minimum order: 10")).toBeTruthy();
    expect(within(link).getByText(/^From .*400.* each$/)).toBeTruthy();
    expect(within(link).getByText("In stock")).toBeTruthy();
  });

  it("marks an out-of-stock supply", () => {
    render(
      <ul>
        <SupplyCard locale="en" item={{ ...item, in_stock: false }} labels={cardLabels} />
      </ul>,
    );
    expect(screen.getByText("Out of stock")).toBeTruthy();
  });
});

describe("TierTable", () => {
  it("lists the base price from the minimum order, then each tier", () => {
    render(
      <TierTable
        basePriceNgwee={item.base_price_ngwee}
        moq={item.moq}
        tiers={item.tiers}
        labels={{
          heading: "Bulk prices",
          quantity: "Quantity",
          unitPrice: "Price each",
          fromQty: (count) => `${count} or more`,
          note: "Your cart applies the price for the quantity you order.",
        }}
      />,
    );
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("cell")[0]?.textContent)).toEqual([
      "10 or more",
      "20 or more",
      "50 or more",
    ]);
  });
});
