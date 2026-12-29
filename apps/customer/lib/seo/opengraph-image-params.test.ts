import { describe, expect, it } from "vitest";

import {
  normalizeOgImageParams,
  OG_IMAGE_DEFAULT_NAME,
  OG_IMAGE_NAME_MAX_LENGTH,
  OG_IMAGE_PRICE_MAX_LENGTH,
} from "./opengraph-image-params";

describe("normalizeOgImageParams", () => {
  it("defaults when name and price are missing or blank", () => {
    expect(normalizeOgImageParams({})).toEqual({
      displayName: OG_IMAGE_DEFAULT_NAME,
      displayPrice: null,
    });
    expect(normalizeOgImageParams({ name: "   ", price: "\t" })).toEqual({
      displayName: OG_IMAGE_DEFAULT_NAME,
      displayPrice: null,
    });
  });

  it("trims and keeps a price when present", () => {
    expect(normalizeOgImageParams({ name: " Itel A70 ", price: " K1,234.56 " })).toEqual({
      displayName: "Itel A70",
      displayPrice: "K1,234.56",
    });
  });

  it("caps name and price length", () => {
    const longName = "x".repeat(OG_IMAGE_NAME_MAX_LENGTH + 50);
    const longPrice = "k".repeat(OG_IMAGE_PRICE_MAX_LENGTH + 10);
    const { displayName, displayPrice } = normalizeOgImageParams({
      name: longName,
      price: longPrice,
    });
    expect(displayName).toHaveLength(OG_IMAGE_NAME_MAX_LENGTH);
    expect(displayPrice).toHaveLength(OG_IMAGE_PRICE_MAX_LENGTH);
  });
});
