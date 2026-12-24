/**
 * Zambian public holidays, so the storefront never promises dispatch or delivery on a day
 * nobody works. Mirrors services/api/app/services/logistics/zambia_holidays.py: the two
 * test files assert the same 2026 and 2027 dates, so change them together.
 *
 * Fixed-date holidays that fall on a Sunday are observed on the Monday after. If that Monday
 * is already a holiday (Easter Monday, for example) it moves on to the next free working
 * day: where the law is unclear we take the later date, so nothing is promised too early.
 * 29 December (National Day of Prayer and Christian Heritage) counts from 2026; 18 October
 * is an ordinary working day from 2026.
 *
 * Kept deliberately small: this ships in the product page's first-load JavaScript.
 */

/** [month, day, fromYear, untilYear]: Women's Day, Youth Day, Kenneth Kaunda Day, Labour
 * Day, Africa Freedom Day, Prayer Day (to 2025), Independence, Christmas, 29 December. */
const FIXED: [number, number, number, number][] = [
  [1, 1, 0, 9999],
  [3, 8, 0, 9999],
  [3, 12, 0, 9999],
  [4, 28, 0, 9999],
  [5, 1, 0, 9999],
  [5, 25, 0, 9999],
  [10, 18, 0, 2025],
  [10, 24, 0, 9999],
  [12, 25, 0, 9999],
  [12, 29, 2026, 9999],
];

const DAY_MS = 864e5;

const EASTER = "e6paum6qi3meyjauf7qi";

/** YYYY-MM-DD of a UTC millisecond time. */
const iso = (time: number): string => new Date(time).toISOString().slice(0, 10);

/** First Monday of a month, as UTC milliseconds. */
const firstMonday = (year: number, month: number): number => {
  const first = Date.UTC(year, month - 1, 1);
  return first + ((8 - new Date(first).getUTCDay()) % 7) * DAY_MS;
};

const cache = new Map<number, Set<string>>();

export function publicHolidays(year: number): ReadonlySet<string> {
  let days = cache.get(year);
  if (days) return days;
  days = new Set<string>();
  // Easter Sunday as days after 22 March (base 36), 2026 to 2045; the test file checks it
  // against the Gregorian algorithm. Past 2045 Easter is simply not listed.
  const after = Number.parseInt(EASTER[year - 2026] ?? "", 36); // NaN outside the table
  if (after >= 0) {
    const easter = Date.UTC(year, 2, 22 + after);
    for (const offset of [-2, -1, 1]) days.add(iso(easter + offset * DAY_MS));
  }
  const heroes = firstMonday(year, 7);
  for (const time of [heroes, heroes + DAY_MS, firstMonday(year, 8)]) days.add(iso(time));
  for (const [month, day, from, until] of FIXED) {
    if (year < from || year > until) continue;
    let time = Date.UTC(year, month - 1, day);
    if (new Date(time).getUTCDay() === 0) {
      do time += DAY_MS;
      while (days.has(iso(time)) || new Date(time).getUTCDay() === 0);
    }
    days.add(iso(time));
  }
  cache.set(year, days);
  return days;
}

/** `isoDate` is YYYY-MM-DD on the Lusaka calendar. */
export const isPublicHoliday = (isoDate: string): boolean =>
  publicHolidays(Number.parseInt(isoDate.slice(0, 4), 10)).has(isoDate);
