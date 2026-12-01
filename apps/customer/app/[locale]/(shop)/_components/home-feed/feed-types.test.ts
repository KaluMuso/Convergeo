import { describe, expect, it } from "vitest";

import { mapFeedListing, type FeedListingWire } from "./feed-types";

const baseWire: FeedListingWire = {
  id: "l1",
  title: "Phone case",
  product_slug: "phone-case",
  vendor_name: "Shop",
  price_ngwee: 8000,
  condition: "new",
  in_stock: true,
  image_public_id: "vendors/acme/hero",
  rating: 0,
  review_count: 0,
  distance_m: null,
};

describe("mapFeedListing", () => {
  it("strips staging-synthetic image_public_id for home feed cards", () => {
    const mapped = mapFeedListing({
      ...baseWire,
      image_public_id: "staging-synthetic/stg-rv-20260719/product-a",
    });
    expect(mapped.imagePublicId).toBeNull();
  });

  it("keeps real Cloudinary public ids", () => {
    const mapped = mapFeedListing(baseWire);
    expect(mapped.imagePublicId).toBe("vendors/acme/hero");
  });
});
