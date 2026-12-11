import { ApiError } from "@vergeo/config";

import type { ContactStepLabels } from "../_components/step-contact";

/** Maps checkout contact-step API errors to plain copy for the phone field. */
export function contactFieldMessageFromApiError(
  error: unknown,
  labels: ContactStepLabels,
): string | null {
  if (!(error instanceof ApiError)) {
    return null;
  }
  switch (error.code) {
    case "checkout.phone_invalid":
      return labels.invalidPhone;
    case "checkout.phone_taken":
      return labels.phoneTaken;
    case "checkout.phone_mismatch":
      return labels.phoneMismatch ?? labels.invalidPhone;
    case "checkout.phone_required": {
      const unverifiedAllowed = error.details.unverified_allowed === true;
      return unverifiedAllowed ? (labels.needContactPhone ?? labels.needPhone) : labels.needPhone;
    }
    default:
      return null;
  }
}

const CONTACT_FIELD_ERROR_CODES = new Set([
  "checkout.phone_invalid",
  "checkout.phone_taken",
  "checkout.phone_mismatch",
  "checkout.phone_required",
]);

export function isCheckoutContactApiError(error: unknown): boolean {
  return error instanceof ApiError && CONTACT_FIELD_ERROR_CODES.has(error.code);
}
