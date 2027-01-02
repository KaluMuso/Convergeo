import { LUSAKA_UTC_OFFSET } from "@vergeo/i18n";

const LUSAKA_OFFSET_MS = 2 * 60 * 60 * 1000;

const LUSAKA_INPUT_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;

/** ISO instant → `datetime-local` value in Lusaka wall-clock time (always UTC+2). */
export function isoToLusakaDatetimeLocal(iso: string | null | undefined): string {
  if (!iso) {
    return "";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Date(date.getTime() + LUSAKA_OFFSET_MS).toISOString().slice(0, 16);
}

/** `datetime-local` value shown as Lusaka wall-clock → ISO instant, or null when invalid. */
export function lusakaDatetimeLocalToIso(value: string): string | null {
  if (!value || !LUSAKA_INPUT_RE.test(value)) {
    return null;
  }
  const date = new Date(`${value}:00${LUSAKA_UTC_OFFSET}`);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

export function lusakaDatetimeLocalMs(value: string): number {
  if (!value) {
    return Number.NaN;
  }
  const iso = lusakaDatetimeLocalToIso(value);
  return iso ? Date.parse(iso) : Number.NaN;
}
