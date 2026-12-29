const LUSAKA_TZ = "Africa/Lusaka";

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
