import { getRolesFromClaims, getRolesFromUser, hasRole, type AppRole } from "@vergeo/auth/roles";
import { useEffect, useState } from "react";

const LISTING_CLASS_ADMIN_ROLES: AppRole[] = ["admin", "superadmin", "moderator"];

/**
 * UI-only: platform staff may override product class on listing forms.
 *
 * Roles granted through `user_roles` + the custom access-token hook only
 * appear in the verified token claims, never in `User.app_metadata`, so both
 * sources are consulted. Fails closed: no user or claims means no picker.
 */
export function canPickListingProductClass(
  user: Parameters<typeof getRolesFromUser>[0],
  claims?: unknown,
): boolean {
  const roles = [...getRolesFromUser(user), ...getRolesFromClaims(claims)];
  return LISTING_CLASS_ADMIN_ROLES.some((role) => hasRole(roles, role));
}

/** Verified claims for the session's access token, or null if unverifiable. */
export async function loadVerifiedClaims(accessToken: string | null | undefined): Promise<unknown> {
  if (!accessToken) {
    return null;
  }
  try {
    const { getBrowserClient } = await import("@vergeo/auth/browser-client-lazy");
    const supabase = await getBrowserClient();
    const { data, error } = await supabase.auth.getClaims(accessToken);
    return error ? null : (data?.claims ?? null);
  } catch {
    return null;
  }
}

/** Hook form: app_metadata immediately, verified claims once they resolve. */
export function useCanPickListingProductClass(
  session:
    { access_token?: string; user?: Parameters<typeof getRolesFromUser>[0] } | null | undefined,
): boolean {
  const accessToken = session?.access_token ?? null;
  const [claims, setClaims] = useState<unknown>(null);

  useEffect(() => {
    let cancelled = false;
    setClaims(null);
    void loadVerifiedClaims(accessToken).then((verified) => {
      if (!cancelled) {
        setClaims(verified);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [accessToken]);

  return canPickListingProductClass(session?.user, claims);
}
