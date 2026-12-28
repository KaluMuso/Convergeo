/**
 * Weekdays ("mon".."sun") every listed shop is open, for the checkout delivery promise. A shop with
 * unknown hours sets no limit: null when no shop publishes hours. An empty list when the shops
 * publish hours but share no day, so no delivery day can be promised and the shop confirms it.
 * Mirrors the API's `common_open_days`.
 */
const WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

export function commonOpenDays(
  lists: ReadonlyArray<readonly string[] | null | undefined>,
): string[] | null {
  const known = lists.filter((days): days is readonly string[] => Boolean(days && days.length));
  if (known.length === 0) return null;
  return WEEK.filter((day) => known.every((days) => days.includes(day)));
}

/**
 * True when published hours leave no day a delivery can be promised on: an empty list (no shared
 * day) or Sunday only. Unknown hours (null) set no limit. Mirrors the API's `NoDeliveryDay`.
 */
export function shopConfirmsDay(openDays?: readonly string[] | null): boolean {
  return openDays != null && !openDays.some((day) => WEEK.includes(day as never) && day !== "sun");
}
