import { loadNamespace, type Locale, type Namespace } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";

import type { Metadata } from "next";

export const CUSTOMER_APP_NAME = "Convergeo";

const LEGACY_CUSTOMER_TITLE_SUFFIX = /\s+[—–-]\s+Convergeo(?:\s+(?:Vendor|Seller|Admin))?\s*$/u;

/** Strip a legacy brand suffix before the root layout adds `| Convergeo`. */
export function customerTabTitle(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed === "") return trimmed;
  return trimmed.replace(LEGACY_CUSTOMER_TITLE_SUFFIX, "").trim();
}

/** Simulate the locale layout title template for contract tests. */
export function resolveCustomerDocumentTitle(
  segment: string | undefined | null,
  appName = CUSTOMER_APP_NAME,
): string | undefined {
  if (segment === undefined || segment === null) return undefined;
  const trimmed = segment.trim();
  if (trimmed === "") return "";
  return `${trimmed} | ${appName}`;
}

/** True when the app brand would read twice in the resolved browser title. */
export function customerDocumentTitleRepeatsAppName(
  segment: string,
  appName = CUSTOMER_APP_NAME,
): boolean {
  const resolved = resolveCustomerDocumentTitle(segment, appName) ?? "";
  const pattern = new RegExp(appName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
  const hits = resolved.match(pattern);
  return (hits?.length ?? 0) > 1;
}

/** True when an absolute document title repeats the app brand word. */
export function customerAbsoluteTitleRepeatsAppName(
  absoluteTitle: string,
  appName = CUSTOMER_APP_NAME,
): boolean {
  const trimmed = absoluteTitle.trim();
  if (trimmed === "") return false;
  const pattern = new RegExp(appName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
  const hits = trimmed.match(pattern);
  return (hits?.length ?? 0) > 1;
}

/**
 * Localised SEO `<title>` from `meta.title`: keeps the master copy (search engines)
 * and skips the root layout `| Convergeo` suffix that doubled the brand.
 */
export function customerSeoDocumentTitle(metaTitle: string): Metadata["title"] {
  return { absolute: metaTitle.trim() };
}

/**
 * Localised `<title>` for a page, from the same message key as its visible heading.
 * The root layout supplies the `%s | Convergeo` template, so this returns just the
 * page name. Server-only: costs no client JS.
 */
export async function getPageTitle(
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
  return t(key, values);
}

/** `title`, plus the page's robots policy when it is not indexed. */
export async function buildPageMetadata(
  locale: string,
  namespace: Namespace,
  key: string,
  robots?: Metadata["robots"],
): Promise<Metadata> {
  const title = await getPageTitle(locale, namespace, key);
  return robots === undefined ? { title } : { title, robots };
}
