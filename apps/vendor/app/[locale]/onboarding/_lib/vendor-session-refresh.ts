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

const REFRESH_FLAG = "vergeo_vendor_role_refresh_tried";

/**
 * Refresh the session once so the new vendor role reaches the token. Returns true when a refresh
 * ran and succeeded. The once-per-tab flag stops a loop if the role still has not landed.
 */
export async function refreshSessionForVendorRole(): Promise<boolean> {
  try {
    if (window.sessionStorage.getItem(REFRESH_FLAG) === "1") {
      return false;
    }
    window.sessionStorage.setItem(REFRESH_FLAG, "1");
  } catch {
    // sessionStorage can be blocked; fall through and try once for this call.
  }
  try {
    const supabase = await getBrowserClient();
    const { data, error } = await supabase.auth.refreshSession();
    return !error && Boolean(data.session);
  } catch {
    return false;
  }
}
