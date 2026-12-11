import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { getRolesFromClaims } from "@vergeo/auth/roles";

type TokenSession = { access_token: string } | null | undefined;

/** Decode the (unverified) payload of a JWT. Display/refresh decisions only, never authorisation. */
function decodeClaims(token: string): Record<string, unknown> | null {
  const part = token.split(".")[1];
  if (!part) {
    return null;
  }
  try {
    const base64 = part.replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const parsed: unknown = JSON.parse(atob(padded));
    return typeof parsed === "object" && parsed !== null
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

/**
 * True when the seller is approved but their current access token was minted before the vendor
 * role was granted. The role hook only writes roles when a token is minted, so an old token keeps
 * the seller locked out until it expires (up to an hour) unless the session is refreshed.
 */
export function needsVendorRoleRefresh(session: TokenSession, approved: boolean): boolean {
  if (!approved || !session?.access_token) {
    return false;
  }
  const claims = decodeClaims(session.access_token);
  if (!claims) {
    return false;
  }
  return !getRolesFromClaims(claims).includes("vendor");
}

const REFRESH_FLAG_PREFIX = "vergeo_vendor_role_refresh:";
const MAX_REFRESH_ATTEMPTS = 3;

/**
 * Refresh the session so the new vendor role reaches the token. Attempts are counted per user in
 * this tab (max 3) so a failed or too-early refresh can be retried, but it can never loop. The
 * counter is cleared once the refreshed token carries the vendor role.
 * Returns true when the refresh ran and produced a session.
 */
export async function refreshSessionForVendorRole(userId: string): Promise<boolean> {
  const key = REFRESH_FLAG_PREFIX + userId;
  let attempts = 0;
  try {
    attempts = Number(window.sessionStorage.getItem(key) ?? "0") || 0;
    if (attempts >= MAX_REFRESH_ATTEMPTS) {
      return false;
    }
    window.sessionStorage.setItem(key, String(attempts + 1));
  } catch {
    // sessionStorage can be blocked; try once for this call.
  }
  try {
    const supabase = await getBrowserClient();
    const { data, error } = await supabase.auth.refreshSession();
    if (error || !data.session) {
      clearAttempts(key);
      return false;
    }
    if (!needsVendorRoleRefresh(data.session, true)) {
      try {
        window.sessionStorage.removeItem(key);
      } catch {
        // ignore
      }
    }
    return true;
  } catch {
    clearAttempts(key);
    return false;
  }
}

/** A refresh that errored did not consume the budget; only "too early" refreshes count. */
function clearAttempts(key: string): void {
  try {
    window.sessionStorage.removeItem(key);
  } catch {
    // ignore
  }
}
