import { ApiError } from "@vergeo/config";

export function resolveVendorOffersError(
  t: (key: string) => string,
  has: (key: string) => boolean,
  caught: unknown,
  fallbackKey: string,
): string {
  if (!(caught instanceof ApiError)) {
    return t(fallbackKey);
  }
  const messageKey = caught.details?.message_key;
  if (typeof messageKey === "string") {
    const key = messageKey.replace(/^vendor\.offers\./, "");
    if (has(key)) {
      return t(key);
    }
  }
  if (caught.code === "offers.open_service_bookings" && has("errors.openServiceBookings")) {
    return t("errors.openServiceBookings");
  }
  if (caught.code === "offers.override_reason_required" && has("errors.overrideReasonRequired")) {
    return t("errors.overrideReasonRequired");
  }
  return t(fallbackKey);
}
