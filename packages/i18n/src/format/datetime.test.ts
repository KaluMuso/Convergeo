import { describe, expect, it } from "vitest";

import { formatLusakaDate, formatLusakaDateTime, formatLusakaDateTimeFromIso } from "./datetime";

describe("formatLusakaDateTime", () => {
  it("formats a known instant on the Lusaka calendar", () => {
    const date = new Date("2026-12-07T06:51:00.000Z");
    expect(formatLusakaDateTime(date, "en")).toBe("Mon, 7 Dec, 08:51");
  });

  it("uses the Lusaka date when UTC is still on the previous calendar day", () => {
    const date = new Date("2026-12-11T23:30:00.000Z");
    expect(formatLusakaDateTime(date, "en")).toBe("Sat, 12 Dec, 01:30");
    expect(formatLusakaDate(date, "en")).toBe("12 Dec 2026");
  });

  it("returns null from invalid ISO", () => {
    expect(formatLusakaDateTimeFromIso("not-a-date", "en")).toBeNull();
  });
});
