import { ApiError } from "@vergeo/config";

const PREFIX = "vendor.taxIds.errors.";

/** Maps API `message_key` to `vendor` namespace keys (without the `vendor.` prefix). */
export function taxIdsErrorKey(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) {
    return fallback;
  }
  const messageKey = error.details.message_key;
  if (typeof messageKey === "string" && messageKey.startsWith(PREFIX)) {
    return `taxIds.errors.${messageKey.slice(PREFIX.length)}`;
  }
  if (error.status === 503) {
    return "taxIds.errors.unavailable";
  }
  return fallback;
}
