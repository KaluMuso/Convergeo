// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import clipsMessages from "../../../../../../../packages/i18n/messages/en/clips.json";

vi.mock("../../../(shop)/_components/cart/mini-cart-drawer", () => ({
  addCartItem: vi.fn(),
}));

import { ClipOverlay } from "./clip-overlay";

import type { Clip, ClipListing } from "../types";

function clip(listings: ClipListing[]): Clip {
  return {
    id: "c1",
    caption: null,
    poster_url: null,
    duration_s: 20,
    renditions: {},
    like_count: 0,
    comment_count: 0,
    view_count: 0,
    published_at: null,
    vendor: { vendor_id: "v1", display_name: "Alpha Traders", slug: "alpha" },
    listings,
  };
}

function renderOverlay(subject: Clip) {
  render(
    <NextIntlClientProvider locale="en" messages={{ clips: clipsMessages }} onError={() => {}}>
      <ClipOverlay clip={subject} locale="en" />
    </NextIntlClientProvider>,
  );
}

afterEach(cleanup);

describe("pinned product card", () => {
  it("shows the first product's name and price without opening anything", () => {
    renderOverlay(clip([{ listing_id: "l1", title: "Solar lamp", price_ngwee: 123_456 }]));

    expect(screen.getByTestId("clip-pinned-title")).toHaveTextContent("Solar lamp");
    expect(screen.getByTestId("clip-pinned-price")).toHaveTextContent("1,234.56");
    expect(screen.queryByTestId("clip-pinned-more")).toBeNull();
    expect(screen.queryByTestId("clip-product-sheet")).toBeNull();
  });

  it("says how many more products are in the sheet", () => {
    renderOverlay(
      clip([
        { listing_id: "l1", title: "Solar lamp", price_ngwee: 10_000 },
        { listing_id: "l2", title: "Charger", price_ngwee: 5_000 },
        { listing_id: "l3", title: "Cable", price_ngwee: 2_000 },
      ]),
    );

    expect(screen.getByTestId("clip-pinned-more")).toHaveTextContent("+2 more");
  });

  it("still shows the price when the product has no name", () => {
    renderOverlay(clip([{ listing_id: "l1", title: null, price_ngwee: 5_000 }]));

    expect(screen.queryByTestId("clip-pinned-title")).toBeNull();
    expect(screen.getByTestId("clip-pinned-price")).toHaveTextContent("50");
  });

  it("opens the same product sheet when tapped", async () => {
    const user = userEvent.setup();
    renderOverlay(clip([{ listing_id: "l1", title: "Solar lamp", price_ngwee: 10_000 }]));

    await user.click(screen.getByTestId("clip-shop-trigger"));

    expect(screen.getByTestId("clip-product-sheet")).toBeInTheDocument();
  });
});
