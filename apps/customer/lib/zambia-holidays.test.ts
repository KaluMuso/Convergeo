import { describe, expect, it } from "vitest";

import { isPublicHoliday, publicHolidays } from "./zambia-holidays";

// Mirrored in services/api/tests/test_zambia_holidays_promise.py: change both together.
const HOLIDAYS_2026 = [
  "2026-01-01",
  "2026-03-09",
  "2026-03-12",
  "2026-04-03",
  "2026-04-04",
  "2026-04-06",
  "2026-04-28",
  "2026-05-01",
  "2026-05-25",
  "2026-07-06",
  "2026-07-07",
  "2026-08-03",
  "2026-10-19",
  "2026-10-24",
  "2026-12-25",
];
const HOLIDAYS_2027 = [
  "2027-01-01",
  "2027-03-08",
  "2027-03-12",
  "2027-03-26",
  "2027-03-27",
  "2027-03-29",
  "2027-04-28",
  "2027-05-01",
  "2027-05-25",
  "2027-07-05",
  "2027-07-06",
  "2027-08-02",
  "2027-10-18",
  "2027-10-25",
  "2027-12-25",
];

describe("zambia public holidays", () => {
  it("matches the API list for 2026 and 2027", () => {
    expect([...publicHolidays(2026)].sort()).toEqual(HOLIDAYS_2026);
    expect([...publicHolidays(2027)].sort()).toEqual(HOLIDAYS_2027);
  });

  it("moves a Sunday holiday to the Monday after", () => {
    expect(isPublicHoliday("2026-10-18")).toBe(false);
    expect(isPublicHoliday("2026-10-19")).toBe(true);
  });

  it("knows Christmas Day and an ordinary day", () => {
    expect(isPublicHoliday("2026-12-25")).toBe(true);
    expect(isPublicHoliday("2026-12-24")).toBe(false);
  });
});
