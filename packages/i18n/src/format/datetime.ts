const LUSAKA_TZ = "Africa/Lusaka";

/** Fixed offset for Africa/Lusaka (CAT, UTC+2, no DST). */
export const LUSAKA_UTC_OFFSET = "+02:00";

const ISO_DAY_RE = /^\d{4}-\d{2}-\d{2}$/;

/** Start of a picked calendar day in Lusaka, ISO-8601 with offset. */
export function lusakaDayStartIso(isoDay: string): string | null {
  return ISO_DAY_RE.test(isoDay) ? `${isoDay}T00:00:00${LUSAKA_UTC_OFFSET}` : null;
}

/** End of a picked calendar day in Lusaka (inclusive), ISO-8601 with offset. */
export function lusakaDayEndIso(isoDay: string): string | null {
  return ISO_DAY_RE.test(isoDay) ? `${isoDay}T23:59:59.999${LUSAKA_UTC_OFFSET}` : null;
}

export function lusakaDayStartMs(isoDay: string): number | null {
  const iso = lusakaDayStartIso(isoDay);
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? null : ms;
}

export function lusakaDayEndMs(isoDay: string): number | null {
  const iso = lusakaDayEndIso(isoDay);
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? null : ms;
}

/** Intl has no bem/nya data; use Zambian English date/time formats. */
function intlLocale(locale: string): string {
  return locale === "fr" || locale === "zh" || locale === "sw" ? locale : "en-ZM";
}

export function formatDate(date: Date, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(date);
}

/** Calendar date on the Lusaka day boundary, e.g. "12 Dec 2026". */
export function formatLusakaDate(date: Date, locale: string): string {
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat(intlLocale(locale), {
    timeZone: LUSAKA_TZ,
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(date);
}

/** Weekday + date + 24h clock on the Lusaka calendar, e.g. "Mon, 7 Dec, 08:51". */
export function formatLusakaDateTime(date: Date, locale: string): string {
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat(intlLocale(locale), {
    timeZone: LUSAKA_TZ,
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

/** Like {@link formatLusakaDateTime} but includes the year for cross-year ranges. */
export function formatLusakaDateTimeWithYear(date: Date, locale: string): string {
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat(intlLocale(locale), {
    timeZone: LUSAKA_TZ,
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

/** Audit log and similar: Lusaka clock with year and seconds. */
export function formatLusakaDateTimeWithYearAndSeconds(date: Date, locale: string): string {
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return new Intl.DateTimeFormat(intlLocale(locale), {
    timeZone: LUSAKA_TZ,
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

export function formatLusakaDateTimeFromIso(iso: string, locale: string): string | null {
  const formatted = formatLusakaDateTime(new Date(iso), locale);
  return formatted || null;
}
