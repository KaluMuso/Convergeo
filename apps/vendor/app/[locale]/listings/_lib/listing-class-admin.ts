import { getRolesFromUser, hasRole, type AppRole } from "@vergeo/auth/roles";

const LISTING_CLASS_ADMIN_ROLES: AppRole[] = ["admin", "superadmin", "moderator"];

/** UI-only: platform staff may override product class on listing forms. */
export function canPickListingProductClass(user: Parameters<typeof getRolesFromUser>[0]): boolean {
  const roles = getRolesFromUser(user);
  return LISTING_CLASS_ADMIN_ROLES.some((role) => hasRole(roles, role));
}
