// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

import { VariantsEditor } from "./variants-editor";

import type { ListingVariantsResponse } from "../[id]/edit/_lib/manage-client";

afterEach(() => cleanup());

const existing: ListingVariantsResponse = {
  listing_id: "listing-1",
  listing_price_ngwee: 20_000,
  stock_mode: "tracked",
  groups: [
    {
      id: "g1",
      name: "Colour",
      display: "swatch",
      values: [
        { id: "v1", label: "Red", swatch_hex: "#C0392B" },
        { id: "v2", label: "Blue", swatch_hex: null },
      ],
    },
  ],
  variants: [
    {
      id: "x1",
      options: ["Red"],
      sku: "R",
      stock_qty: 4,
      price_ngwee: 25_000,
      compare_at_ngwee: null,
      image_public_id: null,
      status: "active",
    },
  ],
};

describe("VariantsEditor validation focus", () => {
  it("focuses the first invalid stock field on save", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    const replaceVariants = vi.fn();
    render(
      <VariantsEditor
        listingId="listing-1"
        client={{
          getVariants: vi.fn().mockResolvedValue(existing),
          replaceVariants,
        }}
        imagePublicIds={["img/1"]}
        stockTracked
        listingPriceNgwee={20_000}
      />,
    );
    await screen.findByTestId("variants-matrix");
    const stock = screen.getByTestId("variants-stock-1");
    fireEvent.change(stock, { target: { value: "" } });
    fireEvent.click(screen.getByTestId("variants-save"));
    await waitFor(() => expect(stock).toHaveFocus());
    expect(stock).toHaveAttribute("aria-invalid", "true");
    expect(replaceVariants).not.toHaveBeenCalled();
  });
});
