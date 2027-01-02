import { loadNamespace, type Locale, type Namespace } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";

import type { Metadata } from "next";

/** Root layout adds `%s · Convergeo Vendor`; strip legacy baked-in brand suffixes. */
const LEGACY_VENDOR_TITLE_SUFFIX = /\s+[—–-]\s+Convergeo(?:\s+(?:Vendor|Seller|Admin))?\s*$/u;

export function vendorTabTitle(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed === "") return trimmed;
  return trimmed.replace(LEGACY_VENDOR_TITLE_SUFFIX, "").trim();
}

export async function getVendorPageTitle(
  locale: string,
  namespace: Namespace,
  key: string,
  values?: Record<string, string | number>,
): Promise<string> {
  const messages = {
    [namespace]: await loadNamespace(locale as Locale, namespace),
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace }) as unknown as (
    key: string,
    values?: Record<string, string | number>,
  ) => string;
  return vendorTabTitle(t(key, values));
}

export async function buildVendorPageMetadata(
  locale: string,
  namespace: Namespace,
  key: string,
  options?: {
    values?: Record<string, string | number>;
    description?: string;
    robots?: Metadata["robots"];
  },
): Promise<Metadata> {
  const title = await getVendorPageTitle(locale, namespace, key, options?.values);
  const meta: Metadata = { title };
  if (options?.description !== undefined) {
    meta.description = options.description;
  }
  if (options?.robots !== undefined) {
    meta.robots = options.robots;
  }
  return meta;
}
