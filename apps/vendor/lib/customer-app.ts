/**
 * Links from the vendor app into the public customer storefront.
 *
 * Uses `NEXT_PUBLIC_SITE_URL` (customer origin) when configured. In development
 * falls back to the local customer dev server. Production builds without a
 * valid URL fail closed — callers must hide or disable storefront links.
 */

/** Dev-only convenience origin; never emitted from a production build. */
const DEV_CUSTOMER_APP_URL = "http://localhost:3000";
/** Public customer origin when NEXT_PUBLIC_SITE_URL is unset in production. */
const PRODUCTION_CUSTOMER_APP_URL = "https://www.vergeo5.com";
/** Customer origin for the staging and preview planes. */
const STAGING_CUSTOMER_APP_URL = "https://customer.staging.vergeo5.com";

function isProductionCustomerOrigin(url: string): boolean {
  try {
    const host = new URL(url).hostname;
    return host === "vergeo5.com" || host === "www.vergeo5.com";
  } catch {
    return false;
  }
}

function normaliseSiteUrl(raw: string | undefined): string | null {
  if (!raw) {
    return null;
  }

  const trimmed = raw.trim();
  if (trimmed.length === 0) {
    return null;
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return null;
  }

  return trimmed.replace(/\/+$/, "");
}

/** Resolve the customer app base URL for the current build, or `null` when unavailable. */
export function getCustomerAppUrl(): string | null {
  const configured = normaliseSiteUrl(process.env.NEXT_PUBLIC_SITE_URL);
  const plane = process.env.NEXT_PUBLIC_DEPLOYMENT_PLANE;

  // A staging build must not send sellers to the live shop, even when the
  // production site URL was copied into the environment.
  if (plane === "staging" || plane === "preview") {
    if (configured && !isProductionCustomerOrigin(configured)) {
      return configured;
    }
    return STAGING_CUSTOMER_APP_URL;
  }

  if (configured) {
    return configured;
  }

  if (plane === "development" || process.env.NODE_ENV !== "production") {
    return DEV_CUSTOMER_APP_URL;
  }

  if (plane === "production") {
    return PRODUCTION_CUSTOMER_APP_URL;
  }

  return null;
}

/** Locale-aware public vendor storefront URL, or `null` when the customer app is unavailable. */
export function getVendorStorefrontUrl(locale: string, slug: string): string | null {
  const base = getCustomerAppUrl();
  if (base === null) {
    return null;
  }

  const trimmedSlug = slug.trim();
  if (!trimmedSlug) {
    return null;
  }

  return `${base}/${locale}/v/${encodeURIComponent(trimmedSlug)}`;
}

/** Public product page on the customer app, or `null` when unavailable. */
export function getCustomerProductUrl(locale: string, slug: string): string | null {
  const base = getCustomerAppUrl();
  if (base === null) {
    return null;
  }

  const trimmedSlug = slug.trim();
  if (!trimmedSlug) {
    return null;
  }

  return `${base}/${locale}/p/${encodeURIComponent(trimmedSlug)}`;
}

/**
 * Absolute customer-app URL for a path (`/en/account/event-team/accept`), used in text the
 * vendor shares outside the app. Falls back to the bare path when the origin is unknown.
 */
export function getCustomerAppPathUrl(path: string): string {
  const base = getCustomerAppUrl();
  const suffix = path.startsWith("/") ? path : `/${path}`;
  return base === null ? suffix : `${base}${suffix}`;
}
