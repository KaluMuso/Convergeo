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
  "2026-10-24",
  "2026-12-25",
  "2026-12-29",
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
  "2027-10-25",
  "2027-12-25",
  "2027-12-29",
];

describe("zambia public holidays", () => {
  it("matches the API list for 2026 and 2027", () => {
    expect([...publicHolidays(2026)].sort()).toEqual(HOLIDAYS_2026);
    expect([...publicHolidays(2027)].sort()).toEqual(HOLIDAYS_2027);
  });

  it("moves a Sunday holiday to the Monday after", () => {
    // 24 October 2027 is a Sunday (Independence Day), so Monday 25 October is off.
    expect(isPublicHoliday("2027-10-24")).toBe(false);
    expect(isPublicHoliday("2027-10-25")).toBe(true);
  });

  it("counts 29 December from 2026 and treats 18 October as a working day from 2026", () => {
    expect(isPublicHoliday("2026-12-29")).toBe(true);
    expect(isPublicHoliday("2030-12-29")).toBe(false); // a Sunday, so Monday 30 December is off
    expect(isPublicHoliday("2030-12-30")).toBe(true);
    expect(isPublicHoliday("2025-12-29")).toBe(false);
    expect(isPublicHoliday("2025-10-18")).toBe(true);
    for (const day of ["2026-10-18", "2026-10-19", "2027-10-18", "2028-10-18"]) {
      expect(isPublicHoliday(day)).toBe(false);
    }
  });

  it("lists Good Friday, Holy Saturday and Easter Monday for 2026 to 2045", () => {
    for (let year = 2026; year <= 2045; year += 1) {
      const a = year % 19;
      const b = Math.floor(year / 100);
      const c = year % 100;
      const g = Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3);
      const h = (19 * a + b - Math.floor(b / 4) - g + 15) % 30;
      const l = (32 + 2 * (b % 4) + 2 * Math.floor(c / 4) - h - (c % 4)) % 7;
      const m = Math.floor((a + 11 * h + 22 * l) / 451);
      const p = h + l - 7 * m + 114;
      const easter = Date.UTC(year, Math.floor(p / 31) - 1, (p % 31) + 1);
      for (const offset of [-2, -1, 1]) {
        const day = new Date(easter + offset * 86_400_000).toISOString().slice(0, 10);
        expect(isPublicHoliday(day)).toBe(true);
      }
    }
  });

  it("never lists a Sunday and never loses a holiday to a collision", () => {
    for (let year = 2026; year <= 2045; year += 1) {
      const days = [...publicHolidays(year)];
      for (const day of days) expect(new Date(`${day}T00:00:00Z`).getUTCDay()).not.toBe(0);
      // 15 fixed and floating holidays are always distinct days, plus 29 December.
      expect(days.length).toBeGreaterThanOrEqual(15);
    }
  });

  it("knows Christmas Day and an ordinary day", () => {
    expect(isPublicHoliday("2026-12-25")).toBe(true);
    expect(isPublicHoliday("2026-12-24")).toBe(false);
  });
});
