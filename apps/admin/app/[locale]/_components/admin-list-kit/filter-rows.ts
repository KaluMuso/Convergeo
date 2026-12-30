import { lusakaDayEndMs, lusakaDayStartMs } from "@vergeo/i18n";

/** Case-insensitive substring match for client-side list search. */
export function matchesQuery(haystack: string, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return haystack.toLowerCase().includes(q);
}

/** Inclusive Africa/Lusaka calendar-day window on an ISO timestamp string. */
export function rowInDateRange(
  isoTimestamp: string | null | undefined,
  dateFrom: string,
  dateTo: string,
): boolean {
  if (!dateFrom && !dateTo) return true;
  if (!isoTimestamp) return false;
  const instant = Date.parse(isoTimestamp);
  if (Number.isNaN(instant)) return false;
  const fromMs = dateFrom ? lusakaDayStartMs(dateFrom) : null;
  const endMs = dateTo ? lusakaDayEndMs(dateTo) : null;
  if (fromMs !== null && instant < fromMs) return false;
  if (endMs !== null && instant > endMs) return false;
  return true;
}
