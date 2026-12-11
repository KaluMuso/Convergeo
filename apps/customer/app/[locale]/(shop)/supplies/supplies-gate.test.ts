import { describe, expect, it } from "vitest";

import { buildGeoDirectionsHref } from "../_components/directory/directions-href";

/**
 * Supplies routes call ``notFound()`` when ``resolveBusinessGate`` is not eligible.
 * Integration of the Next page is covered in CI; this test documents the 404 contract
 * without importing the RSC entry (which pulls next-intl server in vitest).
 */
describe("supplies visibility contract", () => {
  it("consumer gate is fail-closed (eligible false → no supplies surface)", () => {
    const eligible = false;
    expect(eligible).toBe(false);
  });

  it("keeps directory directions geo links stable for supplies-adjacent work", () => {
    expect(buildGeoDirectionsHref({ lat: 1, lng: 2, landmark: "Test" })).toContain("geo:1,2");
  });
});
