import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages } from "next-intl/server";

export type SuppliesTranslator = (key: string, values?: Record<string, string | number>) => string;

/** `catalog.supplies.*` translator for server pages (same pattern as /l/[id]). */
export async function getSuppliesTranslator(locale: string): Promise<SuppliesTranslator> {
  const baseMessages = await getMessages();
  const catalog = await loadNamespace(locale as Locale, "catalog");
  return createTranslator({
    locale,
    messages: { ...baseMessages, catalog } as AbstractIntlMessages,
    namespace: "catalog.supplies",
  }) as unknown as SuppliesTranslator;
}
