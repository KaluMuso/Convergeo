const LUSAKA_DAY = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Africa/Lusaka",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** True when the start's Lusaka calendar day is already over. */
export function eventStartsBeforeToday(iso: string | null | undefined, now = new Date()): boolean {
  if (!iso) {
    return false;
  }
  const start = new Date(iso);
  if (Number.isNaN(start.getTime())) {
    return true;
  }
  return LUSAKA_DAY.format(start) < LUSAKA_DAY.format(now);
}
