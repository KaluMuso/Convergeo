import { describe, expect, it } from "vitest";

import {
  LISTING_PHOTO_EXAMPLE_BAD_PUBLIC_ID,
  LISTING_PHOTO_EXAMPLE_GOOD_PUBLIC_ID,
} from "./listing-photo-examples";

describe("listing photo guidance examples", () => {
  it("points good and bad examples at the December 2026 phone photo", () => {
    expect(LISTING_PHOTO_EXAMPLE_GOOD_PUBLIC_ID).toBe("categories/2026-12/mobile-phones");
    expect(LISTING_PHOTO_EXAMPLE_BAD_PUBLIC_ID).toBe("categories/2026-12/mobile-phones");
  });
});
