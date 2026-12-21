import { LOCALES } from "@vergeo/i18n";

import type { Redirect } from "next/dist/lib/load-custom-routes";

/** Production customer canonical host (www); apex is legacy in DNS. */
export const CUSTOMER_CANONICAL_HOST = "www.vergeo5.com";

/** Bare apex host — must reach `/{defaultLocale}` on the canonical host in one redirect. */
export const CUSTOMER_APEX_HOST = "vergeo5.com";

const LOCALE_PATTERN = LOCALES.join("|");

/**
 * Vercel may also rewrite apex → www at the edge; these Next redirects still
 * guarantee a **single** hop from `vergeo5.com` to `https://www.vergeo5.com/en/...`
 * when both hosts hit the same deployment (no `vergeo5.com` → `www` → `/en` chain).
 */
export function apexHostRedirects(): Redirect[] {
  const apexOnly = [{ type: "host" as const, value: CUSTOMER_APEX_HOST }];
  return [
    {
      source: "/",
      has: apexOnly,
      destination: `https://${CUSTOMER_CANONICAL_HOST}/en`,
      permanent: true,
    },
    {
      source: `/:locale(${LOCALE_PATTERN})`,
      has: apexOnly,
      destination: `https://${CUSTOMER_CANONICAL_HOST}/:locale`,
      permanent: true,
    },
    {
      source: `/:locale(${LOCALE_PATTERN})/:path*`,
      has: apexOnly,
      destination: `https://${CUSTOMER_CANONICAL_HOST}/:locale/:path*`,
      permanent: true,
    },
    {
      // Non-localized resources live outside `[locale]`: keep their path as-is.
      source: `/:path(sitemap\\.xml|robots\\.txt|manifest\\.webmanifest|favicon\\.ico|sitemap|api|_next)/:rest*`,
      has: apexOnly,
      destination: `https://${CUSTOMER_CANONICAL_HOST}/:path/:rest*`,
      permanent: true,
    },
    {
      source: "/:path+",
      has: apexOnly,
      destination: `https://${CUSTOMER_CANONICAL_HOST}/en/:path*`,
      permanent: true,
    },
  ];
}
