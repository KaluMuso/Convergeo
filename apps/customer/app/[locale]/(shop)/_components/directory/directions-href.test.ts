import { describe, expect, it } from "vitest";

import { buildGeoDirectionsHref, buildWebDirectionsHref } from "./directions-href";

describe("directions href builders", () => {
  it("builds geo URI with landmark label", () => {
    expect(
      buildGeoDirectionsHref({ lat: -15.4167, lng: 28.2833, landmark: "East Park Mall" }),
    ).toBe("geo:-15.4167,28.2833?q=-15.4167,28.2833(East%20Park%20Mall)");
  });

  it("builds web maps fallback", () => {
    expect(buildWebDirectionsHref({ lat: -15.4, lng: 28.3 })).toContain("google.com/maps/dir");
  });
});
