import { getRequestConfig } from "next-intl/server";

import { deepMergeMessages } from "./deep-merge";
import { stripEnglishPlaceholdersInTree } from "./english-placeholder";
import englishPlaceholderSidecar from "./english-placeholder-sidecar.json";
import { DEFAULT_LOCALE, LOCALES, type Locale } from "./locales";
import { applyOverlay, isStagingOverlayEnabled, overlayAppliesTo } from "./staging-overlay";

export const NAMESPACES = [
  "common",
  "nav",
  "auth",
  "catalog",
  "clips",
  "search",
  "checkout",
  "orders",
  "vendor",
  "admin",
  "events",
  "services",
  "directory",
  "legal",
  "notifications",
  "account",
  "ai",
  "marketing",
  "customer",
  "social",
] as const;

export type Namespace = (typeof NAMESPACES)[number];

type Messages = { [key: string]: string | Messages };

const namespaceCache = new Map<string, Messages>();

/** Legacy namespace JSON has literal dotted keys; next-intl requires nested objects. */
export function expandDottedKeys(source: Messages): Messages {
  // React Server Components only serialize ordinary objects into Client Components.
  const expanded: Messages = {};

  // Copy object branches first so dotted leaves can join an existing branch.
  for (const [key, value] of Object.entries(source)) {
    if (key.split(".").some((part) => ["__proto__", "prototype", "constructor"].includes(part))) {
      throw new Error(`Unsafe message key: ${key}`);
    }
    if (!key.includes(".")) {
      expanded[key] = typeof value === "string" ? value : expandDottedKeys(value);
    }
  }
  for (const [key, value] of Object.entries(source)) {
    if (!key.includes(".")) continue;
    const parts = key.split(".");
    let branch = expanded;
    for (const part of parts.slice(0, -1)) {
      const existing = Object.hasOwn(branch, part) ? branch[part] : undefined;
      if (typeof existing === "string") throw new Error(`Message key collision: ${key}`);
      if (existing === undefined) branch[part] = {};
      branch = branch[part] as Messages;
    }
    const leaf = parts.at(-1)!;
    if (Object.hasOwn(branch, leaf)) throw new Error(`Message key collision: ${key}`);
    branch[leaf] = typeof value === "string" ? value : expandDottedKeys(value);
  }

  return expanded;
}

function cacheKey(locale: Locale, namespace: Namespace): string {
  return `${locale}:${namespace}`;
}

export function clearMessageCache(): void {
  namespaceCache.clear();
}

export function getLoadedNamespaceKeys(): string[] {
  return [...namespaceCache.keys()];
}

/** Keys still marked ⚠ in JSON for bem/nya native review (#1382); runtime messages are stripped. */
export function getEnglishPlaceholderSidecar(): typeof englishPlaceholderSidecar {
  return englishPlaceholderSidecar;
}

const namespaceLoaders: Record<Namespace, (locale: Locale) => Promise<Messages>> = {
  common: (locale) => import(`../messages/${locale}/common.json`).then((m) => m.default),
  nav: (locale) => import(`../messages/${locale}/nav.json`).then((m) => m.default),
  auth: (locale) => import(`../messages/${locale}/auth.json`).then((m) => m.default),
  catalog: (locale) => import(`../messages/${locale}/catalog.json`).then((m) => m.default),
  clips: (locale) => import(`../messages/${locale}/clips.json`).then((m) => m.default),
  search: (locale) => import(`../messages/${locale}/search.json`).then((m) => m.default),
  checkout: (locale) => import(`../messages/${locale}/checkout.json`).then((m) => m.default),
  orders: (locale) => import(`../messages/${locale}/orders.json`).then((m) => m.default),
  vendor: (locale) => import(`../messages/${locale}/vendor.json`).then((m) => m.default),
  admin: (locale) => import(`../messages/${locale}/admin.json`).then((m) => m.default),
  events: (locale) => import(`../messages/${locale}/events.json`).then((m) => m.default),
  services: (locale) => import(`../messages/${locale}/services.json`).then((m) => m.default),
  directory: (locale) => import(`../messages/${locale}/directory.json`).then((m) => m.default),
  legal: (locale) => import(`../messages/${locale}/legal.json`).then((m) => m.default),
  notifications: (locale) =>
    import(`../messages/${locale}/notifications.json`).then((m) => m.default),
  account: (locale) => import(`../messages/${locale}/account.json`).then((m) => m.default),
  ai: (locale) => import(`../messages/${locale}/ai.json`).then((m) => m.default),
  marketing: (locale) => import(`../messages/${locale}/marketing.json`).then((m) => m.default),
  customer: (locale) => import(`../messages/${locale}/customer.json`).then((m) => m.default),
  social: (locale) => import(`../messages/${locale}/social.json`).then((m) => m.default),
};

export async function loadNamespace(locale: Locale, namespace: Namespace): Promise<Messages> {
  const key = cacheKey(locale, namespace);
  const cached = namespaceCache.get(key);
  if (cached) {
    return cached;
  }

  let raw: Messages;
  try {
    raw = await namespaceLoaders[namespace](locale);
  } catch {
    if (locale !== DEFAULT_LOCALE) {
      return loadNamespace(DEFAULT_LOCALE, namespace);
    }
    namespaceCache.set(key, {});
    return {};
  }

  // A malformed catalog must fail visibly; only missing locale files fall back.
  let messages = expandDottedKeys(raw);
  if (locale === "bem" || locale === "nya") {
    messages = stripEnglishPlaceholdersInTree(messages);
  }
  if (overlayAppliesTo(locale) && isStagingOverlayEnabled()) {
    // Unchecked machine drafts: staging only, never production (see staging-overlay.ts).
    try {
      const overlay = (await import(`../staging-overlay/${locale}/${namespace}.json`)) as {
        default: Messages;
      };
      messages = applyOverlay(messages, expandDottedKeys(overlay.default));
    } catch {
      // No overlay file for this namespace: keep the normal catalog.
    }
  }
  if (locale === DEFAULT_LOCALE) {
    namespaceCache.set(key, messages);
    return messages;
  }
  // Partial locale files overlay English so missing keys never surface as raw key paths.
  const english = await loadNamespace(DEFAULT_LOCALE, namespace);
  const merged = deepMergeMessages(english, messages);
  namespaceCache.set(key, merged);
  return merged;
}

export async function loadMessages(
  locale: Locale,
  namespaces: readonly Namespace[] = ["common"],
): Promise<Record<Namespace, Messages>> {
  const entries = await Promise.all(
    namespaces.map(
      async (namespace) => [namespace, await loadNamespace(locale, namespace)] as const,
    ),
  );

  return Object.fromEntries(entries) as Record<Namespace, Messages>;
}

function parseMessageKey(key: string): {
  namespace: Namespace;
  messageKey: string;
} {
  const dotIndex = key.indexOf(".");
  if (dotIndex === -1) {
    return { namespace: "common", messageKey: key };
  }

  const first = key.slice(0, dotIndex);
  if ((NAMESPACES as readonly string[]).includes(first)) {
    return { namespace: first as Namespace, messageKey: key };
  }

  return { namespace: "common", messageKey: key };
}

function getMessage(messages: Messages, key: string): string | undefined {
  const direct = messages[key];
  if (typeof direct === "string") {
    return direct;
  }
  let node: string | Messages | undefined = messages;
  for (const part of key.split(".")) {
    if (typeof node !== "object" || node === undefined) {
      return undefined;
    }
    node = node[part];
  }
  return typeof node === "string" ? node : undefined;
}

export async function resolveMessage(
  locale: Locale,
  key: string,
  values?: Record<string, string | number>,
): Promise<string> {
  const { namespace, messageKey } = parseMessageKey(key);
  const messages = await loadNamespace(locale, namespace);
  const fallbackMessages =
    locale === DEFAULT_LOCALE ? messages : await loadNamespace(DEFAULT_LOCALE, namespace);

  const template =
    getMessage(messages, messageKey) ?? getMessage(fallbackMessages, messageKey) ?? key;
  return interpolate(template, values);
}

function interpolate(template: string, values?: Record<string, string | number>): string {
  if (!values) {
    return template;
  }

  return template.replace(/\{(\w+)\}/g, (_, token: string) => {
    const value = values[token];
    return value === undefined ? `{${token}}` : String(value);
  });
}

function isLocale(value: string): value is Locale {
  return (LOCALES as readonly string[]).includes(value);
}

type RequestConfigParams = {
  /** Only set when a caller passes one explicitly (e.g. getTranslations({ locale })). */
  locale?: string;
  /** next-intl 4 supplies the route's locale here; `locale` alone is usually undefined. */
  requestLocale?: Promise<string | undefined>;
};

/**
 * Route locales whose ambient request context (getMessages()/getLocale() without an
 * explicit locale) still resolves to English. Until #1969 that context was always
 * English, and now that it follows the route it would start showing bem/nya `common`
 * strings and checkout lines that no native speaker has checked (King, 23 Dec).
 * Text loaded with an explicit locale (loadNamespace, getTranslations({ locale }))
 * is unaffected and keeps showing as before.
 *
 * To lift: once King approves the texts (see the table in
 * /mnt/project-files/i18n/pr-1983-newly-visible-text.md), empty this list and update the
 * "held" test in request.test.ts.
 */
export const AMBIENT_LOCALES_HELD_AT_ENGLISH: readonly Locale[] = ["bem", "nya"];

/** Resolves the locale for a request: explicit locale, else the route's, else English. */
export async function resolveRequestLocale({
  locale,
  requestLocale,
}: RequestConfigParams): Promise<Locale> {
  if (locale) {
    return isLocale(locale) ? locale : DEFAULT_LOCALE;
  }
  const routeLocale = await requestLocale;
  if (!routeLocale || !isLocale(routeLocale)) {
    return DEFAULT_LOCALE;
  }
  return AMBIENT_LOCALES_HELD_AT_ENGLISH.includes(routeLocale) ? DEFAULT_LOCALE : routeLocale;
}

export async function buildRequestConfig(params: RequestConfigParams) {
  const resolvedLocale = await resolveRequestLocale(params);
  const messages = await loadMessages(resolvedLocale, ["common"]);

  return {
    locale: resolvedLocale,
    messages,
    getMessageFallback({ key }: { key: string }) {
      return key;
    },
  };
}

export default getRequestConfig(buildRequestConfig);
