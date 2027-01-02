import { describe, expect, it } from "vitest";

import {
  formatLusakaDate,
  formatLusakaDateTime,
  formatLusakaDateTimeFromIso,
  formatLusakaDateTimeWithYear,
  formatLusakaDateTimeWithYearAndSeconds,
} from "./datetime";

const UTC_NEW_YEARS_EVE = new Date("2026-12-31T23:30:00.000Z");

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

describe("formatLusakaDateTimeWithYearAndSeconds", () => {
  it("includes year and seconds on the Lusaka calendar", () => {
    expect(formatLusakaDateTimeWithYearAndSeconds(new Date("2026-11-19T16:35:25.000Z"), "en")).toBe(
      "Thu, 19 Nov 2026, 18:35:25",
    );
  });

  it("rolls to the next Lusaka year just before midnight UTC on 31 December", () => {
    expect(formatLusakaDateTimeWithYearAndSeconds(UTC_NEW_YEARS_EVE, "en")).toBe(
      "Fri, 1 Jan 2027, 01:30:00",
    );
  });
});

describe("formatLusakaDateTimeWithYear", () => {
  it("includes the year without seconds", () => {
    expect(formatLusakaDateTimeWithYear(UTC_NEW_YEARS_EVE, "en")).toBe("Fri, 1 Jan 2027, 01:30");
  });
});

describe("formatLusakaDate vendor override display", () => {
  it("shows the Lusaka expiry day for an ISO instant near UTC year-end", () => {
    expect(formatLusakaDate(UTC_NEW_YEARS_EVE, "en")).toBe("1 Jan 2027");
  });
});
