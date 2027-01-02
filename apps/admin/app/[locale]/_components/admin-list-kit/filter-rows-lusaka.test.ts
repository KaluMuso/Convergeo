import { describe, expect, it } from "vitest";

import { rowInDateRange } from "./filter-rows";

describe("rowInDateRange (Africa/Lusaka days)", () => {
  const day = "2026-12-12";

  it("keeps 23:30 Lusaka on the chosen day", () => {
    // 23:30 CAT = 21:30 UTC — still 12 Dec in Lusaka
    expect(rowInDateRange("2026-12-12T21:30:00.000Z", day, day)).toBe(true);
  });

  it("keeps 00:30 Lusaka on the chosen day", () => {
    // 00:30 on 13 Dec CAT = 22:30 UTC on 12 Dec — belongs to 13 Dec in Lusaka
    expect(rowInDateRange("2026-12-12T22:30:00.000Z", "2026-12-13", "2026-12-13")).toBe(true);
    expect(rowInDateRange("2026-12-12T22:30:00.000Z", day, day)).toBe(false);
  });

  it("includes the whole day when from and to are the same date", () => {
    expect(rowInDateRange("2026-12-11T22:00:00.000Z", day, day)).toBe(true); // midnight Lusaka
    expect(rowInDateRange("2026-12-12T21:59:59.999Z", day, day)).toBe(true); // last ms Lusaka
    expect(rowInDateRange("2026-12-12T22:00:00.000Z", day, day)).toBe(false); // next Lusaka day
  });
});
