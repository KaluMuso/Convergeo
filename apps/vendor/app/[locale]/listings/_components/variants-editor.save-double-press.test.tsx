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
      values: [{ id: "v1", label: "Red", swatch_hex: "#C0392B" }],
    },
  ],
  variants: [
    {
      id: "x1",
      options: ["Red"],
      sku: "R",
      stock_qty: 4,
      price_ngwee: null,
      compare_at_ngwee: null,
      image_public_id: null,
      status: "active",
    },
  ],
};

describe("VariantsEditor save button", () => {
  it("sends only one replace when save is double-pressed", async () => {
    let resolve!: () => void;
    const replaceVariants = vi.fn(
      () =>
        new Promise<ListingVariantsResponse>((res) => {
          resolve = () => res(existing);
        }),
    );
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
    const save = await screen.findByTestId("variants-save");
    fireEvent.click(save);
    fireEvent.click(save);
    await waitFor(() => expect(replaceVariants).toHaveBeenCalledTimes(1));
    expect(save).toHaveAttribute("aria-disabled", "true");
    expect(save).not.toBeDisabled();
    resolve();
  });
});
