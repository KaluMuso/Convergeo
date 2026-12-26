import { ApiError } from "@vergeo/config";

export type BookingBlockedKey =
  "errors.providerUnavailable" | "errors.paymentsOff";

/** Why nobody can book this right now, as a `services.booking` key; null for any other failure. */
export function bookingBlockedKey(error: unknown): BookingBlockedKey | null {
  if (!(error instanceof ApiError)) return null;
  if (error.code === "payments_disabled") return "errors.paymentsOff";
  return error.details?.message_key ===
    "services.booking.errors.providerUnavailable"
    ? "errors.providerUnavailable"
    : null;
}
