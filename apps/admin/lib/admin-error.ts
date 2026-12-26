import { ApiError } from "@vergeo/config";

/** What went wrong, in the terms a staff member can act on. */
export type AdminErrorKind =
  | "forbidden"
  | "signedOut"
  | "conflict"
  | "invalid"
  | "rateLimited"
  | "notFound"
  | "network"
  | "server"
  | "unknown";

/** Sort an API failure by what staff should do next (not by HTTP detail). */
export function classifyAdminError(error: unknown): AdminErrorKind {
  if (!(error instanceof ApiError)) return "unknown";
  if (error.status === 0 || error.code === "network_error") return "network";
  if (error.status === 401 || error.code === "unauthenticated") return "signedOut";
  if (error.status === 403 || error.code === "forbidden") return "forbidden";
  if (error.status === 404) return "notFound";
  if (error.status === 409 || error.status === 412) return "conflict";
  if (error.status === 400 || error.status === 422) return "invalid";
  if (error.status === 429 || error.code === "rate_limited") return "rateLimited";
  if (error.status >= 500) return "server";
  return "unknown";
}

/**
 * The sentence for a failure. `t` is bound to `admin.requestErrors`.
 * `fallback` is the screen's own sentence saying which action failed: it leads, and
 * the cause follows. When the cause is only "unknown", the fallback stands alone.
 */
export function adminErrorMessage(
  error: unknown,
  t: (key: AdminErrorKind) => string,
  fallback?: string,
): string {
  const kind = classifyAdminError(error);
  if (kind === "unknown" && fallback) return fallback;
  return fallback ? `${fallback} ${t(kind)}` : t(kind);
}
