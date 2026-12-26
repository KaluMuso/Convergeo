/**
 * Event times in the form are Lusaka wall-clock times, whatever the phone is set to:
 * the event page shows Lusaka time to every guest. Zambia is UTC+2 all year.
 */
const LUSAKA_OFFSET = "+02:00";
const LUSAKA_OFFSET_MS = 2 * 60 * 60 * 1000;

/** An API timestamp as the value of a `datetime-local` field. */
export function toLusakaInput(iso: string | null | undefined): string {
  const time = iso ? Date.parse(iso) : Number.NaN;
  return Number.isFinite(time) ? new Date(time + LUSAKA_OFFSET_MS).toISOString().slice(0, 16) : "";
}

/** The value of a `datetime-local` field as an API timestamp. */
export function fromLusakaInput(value: string): string {
  return new Date(`${value}${LUSAKA_OFFSET}`).toISOString();
}
