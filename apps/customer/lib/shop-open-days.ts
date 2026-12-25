/**
 * Weekdays ("mon".."sun") every listed shop is open, for the checkout delivery promise. A shop with
 * unknown hours sets no limit. Null when no shop publishes hours or the shops share no day, so the
 * promise falls back to the normal working days. Mirrors the API's `common_open_days`.
 */
const WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

export function commonOpenDays(
  lists: ReadonlyArray<readonly string[] | null | undefined>,
): string[] | null {
  const known = lists.filter((days): days is readonly string[] => Boolean(days && days.length));
  if (known.length === 0) return null;
  const shared = WEEK.filter((day) => known.every((days) => days.includes(day)));
  return shared.length > 0 ? shared : null;
}
