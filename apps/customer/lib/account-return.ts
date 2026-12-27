import { sanitizeNextPath } from "@vergeo/auth/safe-next";

/** Request header the middleware uses to tell the account guard which page was asked for. */
export const RETURN_HEADER = "x-vergeo-return-to";

/**
 * Sign-in address for a signed-out visit to an account page. Only our own
 * account pages in the same language are accepted as the way back; anything
 * else returns to the account home.
 */
export function accountLoginPath(locale: string, requested: string | null | undefined): string {
  const home = `/${locale}/account`;
  const safe = sanitizeNextPath(locale, requested, home);
  const path = safe.split(/[?#]/)[0]!;
  const back = path === home || path.startsWith(`${home}/`) ? safe : home;
  return `/${locale}/login?next=${back === home ? home : encodeURIComponent(back)}`;
}
