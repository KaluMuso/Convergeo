import { ApiError } from "@vergeo/config";

export type AdminPauseBody = {
  note: string | null;
  force?: boolean;
  reason?: string | null;
};

/** Client guard: force-pause must ship a non-blank override reason. */
export function buildAdminPauseBody(
  pause: boolean,
  note: string | null,
  force: boolean,
  reason: string,
): { ok: true; body: AdminPauseBody } | { ok: false; messageKey: "errors.overrideReasonRequired" } {
  const trimmedNote = note?.trim().slice(0, 500) || null;
  if (!pause || !force) {
    return { ok: true, body: { note: trimmedNote } };
  }
  const trimmedReason = reason.trim().slice(0, 500);
  if (!trimmedReason) {
    return { ok: false, messageKey: "errors.overrideReasonRequired" };
  }
  return { ok: true, body: { note: trimmedNote, force: true, reason: trimmedReason } };
}

export function resolveAdminOffersError(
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
    const candidates = [
      messageKey.replace(/^admin\.offers\./, ""),
      messageKey.replace(/^vendor\.offers\./, ""),
    ];
    for (const key of candidates) {
      if (has(key)) {
        return t(key);
      }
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

export function isOpenServiceBookingsConflict(caught: unknown): boolean {
  return caught instanceof ApiError && caught.code === "offers.open_service_bookings";
}
