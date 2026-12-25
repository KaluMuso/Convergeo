import {
  CSP_NONCE_PLACEHOLDER,
  appendCspReporting,
  applyReportOnlyCspNonce,
  handleCspReportRequest,
  isCspReportRequest,
  mergeSessionCookies,
  updateSession,
} from "@vergeo/auth/middleware";
import { buildConnectSrc, CSP_ORIGINS, cspSha256Source } from "@vergeo/config/security-headers";
import { DEFAULT_LOCALE, LOCALES } from "@vergeo/i18n";
import { THEME_SCRIPT } from "@vergeo/ui/src/theme-script";
import { type NextRequest } from "next/server";
import createMiddleware from "next-intl/middleware";

import { RETURN_HEADER } from "./lib/account-return";
import { isPublicCustomerRoute } from "./lib/public-routes";

const intlMiddleware = createMiddleware({
  locales: [...LOCALES],
  defaultLocale: DEFAULT_LOCALE,
  localePrefix: "always",
});

const NONCE = `'nonce-${CSP_NONCE_PLACEHOLDER}'`;

// The pre-paint theme bootstrap is a static inline script (identical bytes on every
// request), so it is allowed by hash rather than nonce: no policy weakening, and ISR
// pages stay static. Computed once per isolate.
let themeScriptHash: Promise<string> | undefined;
function getThemeScriptHash(): Promise<string> {
  themeScriptHash ??= cspSha256Source(THEME_SCRIPT);
  return themeScriptHash;
}

export function buildReportOnlyCsp(lenco: boolean, inlineScriptHashes: string[] = []): string {
  const hashes = inlineScriptHashes.length > 0 ? ` ${inlineScriptHashes.join(" ")}` : "";
  const scriptExtra = lenco ? ` ${CSP_ORIGINS.lencoWidget}` : "";
  const frameExtra = lenco ? ` ${CSP_ORIGINS.lencoWidget}` : "";
  const connectExtra = lenco ? ` ${CSP_ORIGINS.lencoWidget} ${CSP_ORIGINS.lencoApi}` : "";
  const connectSrc = buildConnectSrc(
    process.env,
    `${CSP_ORIGINS.ga4Connect} ${CSP_ORIGINS.sentryIngest}${connectExtra}`,
  );
  // Omit upgrade-insecure-requests from report-only — browsers ignore it there and
  // log a console warning. Enforced CSP (next.config) still upgrades in production.
  const base = [
    "default-src 'self'",
    `script-src 'self' 'strict-dynamic' ${NONCE}${hashes} https: ${CSP_ORIGINS.ga4Script}${scriptExtra}`,
    "style-src 'self' 'unsafe-inline'",
    `img-src 'self' data: blob: ${CSP_ORIGINS.cloudinary} ${CSP_ORIGINS.ga4Img}`,
    "font-src 'self' data:",
    `connect-src ${connectSrc}`,
    `frame-src 'self'${frameExtra}`,
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "media-src 'self'",
    "base-uri 'self'",
    "object-src 'none'",
    "frame-ancestors 'self'",
    `form-action 'self'${lenco ? ` ${CSP_ORIGINS.lencoWidget}` : ""}`,
  ].join("; ");
  return appendCspReporting(base);
}

export function isCheckoutCardRoute(pathname: string): boolean {
  const [locale, checkout, card, paymentId, ...rest] = pathname.split("/").filter(Boolean);
  return (
    rest.length === 0 &&
    typeof paymentId === "string" &&
    paymentId.length > 0 &&
    LOCALES.includes(locale as (typeof LOCALES)[number]) &&
    checkout === "checkout" &&
    card === "card"
  );
}

export default async function middleware(request: NextRequest) {
  if (isCspReportRequest(request)) {
    return handleCspReportRequest(request);
  }

  // Always overwritten, so a visitor cannot choose it. The account guard reads it
  // to bring a signed-out shopper back to the page they tapped.
  request.headers.set(RETURN_HEADER, `${request.nextUrl.pathname}${request.nextUrl.search}`);

  // Public pages verify the session JWT offline (no Supabase round trip, no cookie
  // writes, cacheable). Everything else keeps the full server-side getUser() check.
  const session = await updateSession(request, {
    verify: isPublicCustomerRoute(request.nextUrl.pathname, request.method) ? "local" : "server",
  });
  const localeResponse = intlMiddleware(request);
  const response = mergeSessionCookies(session.response, localeResponse);
  return applyReportOnlyCspNonce(
    request,
    response,
    buildReportOnlyCsp(isCheckoutCardRoute(request.nextUrl.pathname), [await getThemeScriptHash()]),
  );
}

export const config = {
  // The previous matcher only ran on "/", locale-prefixed paths, and the CSP
  // report endpoint — any other locale-less path (e.g. `/cart`, `/wishlist`,
  // a stale bookmark, a bot hitting `/sw.js`) never reached `intlMiddleware`,
  // so next-intl never got the chance to redirect it to `/{locale}/...`.
  // Next's `/[locale]` dynamic segment then bound the raw first path segment
  // (e.g. "cart", "sw.js") as the locale, which isn't a valid BCP-47 tag —
  // `IntlMessageFormat` throws constructing any interpolated message with
  // that locale, surfacing in production as `INVALID_MESSAGE` (5000+
  // occurrences). Match every app path except Next internals, API routes,
  // and files with an extension (static assets) so the redirect actually runs.
  matcher: ["/api/csp-report", "/((?!api|_next|_vercel|.*\\..*).*)"],
};
