/**
 * Zambian public holidays, so the storefront never promises dispatch or delivery on a day
 * nobody works. Mirrors services/api/app/services/logistics/zambia_holidays.py: the two
 * test files assert the same 2026 and 2027 dates, so change them together.
 *
 * Fixed-date holidays that fall on a Sunday are observed on the Monday after.
 */

const FIXED: ReadonlyArray<readonly [month: number, day: number]> = [
  [1, 1], // New Year's Day
  [3, 8], // International Women's Day
  [3, 12], // Youth Day
  [4, 28], // Kenneth Kaunda Day
  [5, 1], // Labour Day
  [5, 25], // Africa Freedom Day
  [10, 18], // National Day of Prayer
  [10, 24], // Independence Day
  [12, 25], // Christmas Day
];

const DAY_MS = 86_400_000;

function utc(year: number, month: number, day: number): Date {
  return new Date(Date.UTC(year, month - 1, day));
}

export function toIsoDate(date: Date): string {
  return date.toISOString().slice(0, 10);
}

/** Western Easter Sunday (anonymous Gregorian algorithm). */
export function easterSunday(year: number): Date {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7;
  const m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31);
  const day = ((h + l - 7 * m + 114) % 31) + 1;
  return utc(year, month, day);
}

function firstMonday(year: number, month: number): Date {
  const first = utc(year, month, 1);
  return new Date(first.getTime() + ((8 - first.getUTCDay()) % 7) * DAY_MS);
}

const cache = new Map<number, ReadonlySet<string>>();

export function publicHolidays(year: number): ReadonlySet<string> {
  const cached = cache.get(year);
  if (cached) return cached;
  const days = new Set<string>();
  for (const [month, day] of FIXED) {
    const holiday = utc(year, month, day);
    days.add(toIsoDate(holiday.getUTCDay() === 0 ? new Date(holiday.getTime() + DAY_MS) : holiday));
  }
  const easter = easterSunday(year).getTime();
  for (const offset of [-2, -1, 1]) days.add(toIsoDate(new Date(easter + offset * DAY_MS)));
  const heroes = firstMonday(year, 7).getTime();
  days.add(toIsoDate(new Date(heroes))); // Heroes' Day
  days.add(toIsoDate(new Date(heroes + DAY_MS))); // Unity Day
  days.add(toIsoDate(firstMonday(year, 8))); // Farmers' Day
  cache.set(year, days);
  return days;
}

/** `isoDate` is YYYY-MM-DD on the Lusaka calendar. */
export function isPublicHoliday(isoDate: string): boolean {
  return publicHolidays(Number.parseInt(isoDate.slice(0, 4), 10)).has(isoDate);
}
