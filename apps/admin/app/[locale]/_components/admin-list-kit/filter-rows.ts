/** Case-insensitive substring match for client-side list search. */
export function matchesQuery(haystack: string, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return haystack.toLowerCase().includes(q);
}

function dayStartMs(isoDay: string): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(isoDay)) return null;
  return Date.parse(`${isoDay}T00:00:00.000Z`);
}

/** Inclusive UTC-day window filter on an ISO timestamp string. */
export function rowInDateRange(
  isoTimestamp: string | null | undefined,
  dateFrom: string,
  dateTo: string,
): boolean {
  if (!dateFrom && !dateTo) return true;
  if (!isoTimestamp) return false;
  const instant = Date.parse(isoTimestamp);
  if (Number.isNaN(instant)) return false;
  const fromMs = dateFrom ? dayStartMs(dateFrom) : null;
  const toMs = dateTo ? dayStartMs(dateTo) : null;
  if (fromMs !== null && instant < fromMs) return false;
  if (toMs !== null) {
    const endMs = toMs + 86_400_000 - 1;
    if (instant > endMs) return false;
  }
  return true;
}
