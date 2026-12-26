/**
 * Single source of truth for links from the customer app into the vendor app.
 *
 * The vendor app origin is read from `NEXT_PUBLIC_VENDOR_APP_URL` (inlined at
 * build time by Next). In development the local vendor dev server is used as a
 * convenience fallback, but in a PRODUCTION build an absent/invalid value fails
 * CLOSED: callers receive `null` and must render an unavailable state rather
 * than emit a broken `http://localhost:3001` link that would silently break the
 * vendor-acquisition funnel in production.
 *
 * `process.env.NEXT_PUBLIC_VENDOR_APP_URL` and `process.env.NODE_ENV` are
 * referenced as static member expressions so Next can inline them into the
 * client bundle — do not read them via a computed key.
 */

export const VENDOR_ONBOARDING_PATH = "/onboarding";

/** Dev-only convenience origin; never emitted from a production build. */
const DEV_VENDOR_APP_URL = "http://localhost:3001";

/** Validate + normalise a candidate vendor-app base URL, or `null` if unusable. */
function normaliseVendorAppUrl(raw: string | undefined): string | null {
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

  // Only real web origins are usable for a cross-app link.
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return null;
  }

  // Drop any trailing slash so locale/path joins stay clean.
  return trimmed.replace(/\/+$/, "");
}

/**
 * Resolve the vendor app base URL for the current build, or `null` when it is
 * unconfigured/invalid in a production build (fail closed — never localhost).
 */
export function getVendorAppUrl(): string | null {
  const configured = normaliseVendorAppUrl(process.env.NEXT_PUBLIC_VENDOR_APP_URL);
  if (configured) {
    return configured;
  }

  if (process.env.NODE_ENV === "production") {
    return null;
  }

  return DEV_VENDOR_APP_URL;
}

/** True when a usable vendor-app URL exists for this build. */
export function isVendorAppConfigured(): boolean {
  return getVendorAppUrl() !== null;
}

/**
 * Locale-aware vendor onboarding/signup URL, or `null` when the vendor app is
 * unavailable (a production build without `NEXT_PUBLIC_VENDOR_APP_URL`).
 */
export function getVendorSignupUrl(locale: string): string | null {
  const base = getVendorAppUrl();
  if (base === null) {
    return null;
  }

  return `${base}/${locale}${VENDOR_ONBOARDING_PATH}`;
}

/** Locale-aware vendor portal home URL for returning sellers, or `null` when unavailable. */
export function getVendorPortalUrl(locale: string): string | null {
  const base = getVendorAppUrl();
  if (base === null) {
    return null;
  }

  return `${base}/${locale}`;
}

/**
 * Canonical vendor-portal origin used for the invite sign-in links on /sell when
 * `NEXT_PUBLIC_VENDOR_APP_URL` is not configured. The invite flow only needs the
 * sign-in page, so these links never fail closed (a disabled button on /sell made
 * invited sellers unable to continue). Never localhost.
 */
export const DEFAULT_VENDOR_APP_ORIGIN = "https://vendor.vergeo5.com";

export const VENDOR_LOGIN_PATH = "/login";

/**
 * Locale-aware vendor sign-in URL for invited sellers. Prefers the configured
 * origin; otherwise the canonical production origin (dev: local vendor server).
 */
export function getVendorLoginUrl(locale: string): string {
  const base = getVendorAppUrl() ?? DEFAULT_VENDOR_APP_ORIGIN;
  return `${base}/${locale}${VENDOR_LOGIN_PATH}`;
}

export const VENDOR_SIGNUP_PATH = "/signup";

/**
 * Locale-aware self-serve seller sign-up URL (Start selling → create account →
 * KYC). Like the sign-in link it never fails closed: it falls back to the
 * canonical production origin, never localhost in a production build.
 */
export function getVendorJoinUrl(locale: string): string {
  const base = getVendorAppUrl() ?? DEFAULT_VENDOR_APP_ORIGIN;
  return `${base}/${locale}${VENDOR_SIGNUP_PATH}`;
}

/** An event's door scanner, for people invited to its team. Same fallback as sign-in. */
export function getVendorEventScannerUrl(locale: string, eventId: string): string {
  const base = getVendorAppUrl() ?? DEFAULT_VENDOR_APP_ORIGIN;
  return `${base}/${locale}/events/${encodeURIComponent(eventId)}/scan`;
}
