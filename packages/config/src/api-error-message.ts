/**
 * One map from API error codes to plain-language sentences, shared by the customer,
 * vendor and admin apps for money and photo actions. The API returns stable codes;
 * the UI never shows a raw code or "Request failed".
 *
 * Sentences live in `common.json` under `apiErrors.<key>` (all locales). A screen
 * builds its message bag once with `apiErrorMessages(t)` and calls
 * `apiErrorSentence(error, bag)`; a null result means "no mapped sentence", so the
 * screen keeps its own fallback.
 */
import { ApiError } from "./api-client";

/** Every key that has an `apiErrors.*` sentence. */
export const API_ERROR_KEYS = [
  "network",
  "signedOut",
  "forbidden",
  "rateLimited",
  "server",
  "paymentsDisabled",
  "payoutsDisabled",
  "invalidPayerNumber",
  "payerNumberRequired",
  "railMismatch",
  "railNotAllowed",
  "notPayable",
  "initiationRejected",
  "cartEmpty",
  "cartChanged",
  "reservationExpired",
  "stockUnavailable",
  "pilotOrderLimit",
  "outsideDeliveryZone",
  "codIneligible",
  "alreadyCollected",
  "cancelUnverified",
  "nothingToCancel",
  "refundDestinationMismatch",
  "refundDestinationUnverified",
  "payoutMethodNameMismatch",
  "payoutMethodHeld",
  "payoutRailNumberMismatch",
  "reauthRequired",
  "reauthFailed",
  "nothingToPayout",
  "insufficientBalance",
  "payoutHoldNotElapsed",
  "kycIncomplete",
  "imageLimitReached",
  "duplicateImage",
  "fileTooLarge",
  "unsupportedImageKind",
  "compareAtTooHigh",
] as const;

export type ApiErrorKey = (typeof API_ERROR_KEYS)[number];
export type ApiErrorMessages = Partial<Record<ApiErrorKey, string>>;

const CODE_TO_KEY: Record<string, ApiErrorKey> = {
  rate_limited: "rateLimited",
  payments_disabled: "paymentsDisabled",
  payouts_disabled: "payoutsDisabled",
  payouts_suppressed_on_staging: "payoutsDisabled",
  "checkout.invalid_payer_number": "invalidPayerNumber",
  "checkout.payer_number_required": "payerNumberRequired",
  "checkout.rail_number_mismatch": "railMismatch",
  "checkout.rail_not_allowed": "railNotAllowed",
  "payment.not_payable": "notPayable",
  "payment.initiation_rejected": "initiationRejected",
  "checkout.cart_empty": "cartEmpty",
  "checkout.cart_changed": "cartChanged",
  "checkout.reservation_expired": "reservationExpired",
  "checkout.stock_unavailable": "stockUnavailable",
  "checkout.pilot_order_limit": "pilotOrderLimit",
  "checkout.outside_delivery_zone": "outsideDeliveryZone",
  "checkout.cod_ineligible": "codIneligible",
  "payment.already_collected": "alreadyCollected",
  "payment.cancel_unverified": "cancelUnverified",
  "payment.nothing_to_cancel": "nothingToCancel",
  "refund.destination_mismatch": "refundDestinationMismatch",
  "refund.destination_unverified": "refundDestinationUnverified",
  payout_method_name_mismatch: "payoutMethodNameMismatch",
  payout_method_held: "payoutMethodHeld",
  "payout.rail_number_mismatch": "payoutRailNumberMismatch",
  reauth_required: "reauthRequired",
  reauth_failed: "reauthFailed",
  nothing_to_payout: "nothingToPayout",
  insufficient_released_balance: "insufficientBalance",
  escrow_hold_not_elapsed: "payoutHoldNotElapsed",
  kyc_incomplete: "kycIncomplete",
  kyc_not_approved: "kycIncomplete",
  image_limit_reached: "imageLimitReached",
  duplicate_image: "duplicateImage",
  file_too_large: "fileTooLarge",
  unsupported_resource_kind: "unsupportedImageKind",
  invalid_compare_at: "compareAtTooHigh",
};

/** The message key for an error, or null when it is not an `ApiError` we can explain. */
export function apiErrorKey(error: unknown): ApiErrorKey | null {
  if (!(error instanceof ApiError)) return null;
  const mapped = CODE_TO_KEY[error.code];
  if (mapped) return mapped;
  if (error.status === 0 || error.code === "network_error") return "network";
  if (error.status === 401 || error.code === "unauthenticated") return "signedOut";
  if (error.status === 403 || error.code === "forbidden") return "forbidden";
  if (error.status === 429) return "rateLimited";
  if (error.status >= 500) return "server";
  return null;
}

/** Build the message bag from a `t` bound to the `common` namespace's `apiErrors` keys. */
export function apiErrorMessages(t: (key: `apiErrors.${ApiErrorKey}`) => string): ApiErrorMessages {
  const bag: ApiErrorMessages = {};
  for (const key of API_ERROR_KEYS) bag[key] = t(`apiErrors.${key}`);
  return bag;
}

/** The plain sentence for an error, or null so the caller can use its own fallback. */
export function apiErrorSentence(error: unknown, messages: ApiErrorMessages): string | null {
  const key = apiErrorKey(error);
  return key ? (messages[key] ?? null) : null;
}
