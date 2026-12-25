import { describe, expect, it } from "vitest";

import {
  isIllustrationImage,
  withoutIllustrations,
} from "./illustration-marker";

describe("illustration marker", () => {
  it("matches only the illustration folder segment", () => {
    expect(isIllustrationImage("listings/v1/illustration/ai_s_0")).toBe(true);
    expect(isIllustrationImage("illustration/ai_s_0")).toBe(true);
    expect(isIllustrationImage("listings/v1/my-illustration-photo")).toBe(
      false,
    );
  });

  it("drops illustrations from Google and social image lists", () => {
    expect(
      withoutIllustrations([
        "listings/v1/p1",
        "listings/v1/illustration/ai_s_0",
      ]),
    ).toEqual(["listings/v1/p1"]);
  });
});
