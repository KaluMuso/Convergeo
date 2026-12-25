import { describe, expect, it } from "vitest";

import { commonOpenDays } from "./shop-open-days";

describe("commonOpenDays", () => {
  it("keeps the days every shop is open", () => {
    expect(
      commonOpenDays([
        ["mon", "tue", "wed", "thu", "fri"],
        ["wed", "thu", "fri", "sat"],
      ]),
    ).toEqual(["wed", "thu", "fri"]);
  });

  it("treats unknown hours as no limit", () => {
    expect(commonOpenDays([null, ["mon", "tue"], undefined, []])).toEqual(["mon", "tue"]);
  });

  it("returns null when nobody publishes hours", () => {
    expect(commonOpenDays([])).toBeNull();
    expect(commonOpenDays([null, []])).toBeNull();
  });

  it("returns an empty list, not null, when the shops share no day", () => {
    expect(commonOpenDays([["mon"], ["tue"]])).toEqual([]);
  });
});
