import { describe, expect, it } from "vitest";

import { flagEntityHeading } from "./flag-entity-heading";

const t = (key: string) => key;

describe("flagEntityHeading", () => {
  it("prefers a human label when present", () => {
    expect(
      flagEntityHeading("Kettle listing", "11111111-1111-1111-1111-111111111111", "listing", t),
    ).toBe("Kettle listing");
  });

  it("never shows a bare id for a review report", () => {
    expect(flagEntityHeading(null, "11111111-1111-1111-1111-111111111111", "review", t)).toBe(
      "unknownReview",
    );
  });
});
