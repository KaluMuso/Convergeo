import { loadNamespace, type Locale } from "@vergeo/i18n";

import type { VerticalChromeLabels } from "./directory-vertical-chrome";

function readString(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  return typeof value === "string" ? value : "";
}

export async function loadVerticalChromeLabels(locale: string): Promise<VerticalChromeLabels> {
  const messages = await loadNamespace(locale as Locale, "verticals");
  const chrome = (messages.chrome ?? {}) as Record<string, unknown>;
  return {
    back: readString(chrome, "back"),
    trustStrip: readString(chrome, "trustStrip"),
    vendorMarkAria: readString(chrome, "vendorMarkAria"),
  };
}
