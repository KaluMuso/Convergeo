import { ApiError } from "@vergeo/config";

import { classifyVendorError, vendorErrorMessageKey } from "../../_lib/vendor-errors";

/** Maps API error codes to vendor.onboarding.errors keys — never surface raw codes in UI. */
const CODE_TO_ONBOARDING_KEY: Record<string, string> = {
  validation_error: "onboarding.errors.validationFailed",
  kyc_invalid_transition: "onboarding.errors.draftLocked",
  file_too_large: "onboarding.errors.fileTooLarge",
  unsupported_resource_kind: "onboarding.errors.uploadFailed",
  configuration_error: "onboarding.errors.uploadFailed",
  momo_account_not_found: "onboarding.errors.momoNotFound",
  lenco_resolve_failed: "onboarding.errors.momoCheckUnavailable",
};

export type OnboardingErrorScope = "load" | "save" | "submit" | "upload";

const FALLBACK_BY_SCOPE: Record<OnboardingErrorScope, string> = {
  load: "onboarding.errors.loadFailed",
  save: "onboarding.errors.saveFailed",
  submit: "onboarding.errors.submitFailed",
  upload: "onboarding.kyc.uploadFailed",
};

/**
 * Resolve a user-facing onboarding message key from an API or upload failure.
 */
export function onboardingErrorMessageKey(error: unknown, scope: OnboardingErrorScope): string {
  // Any error carrying a string `code` maps (not only ApiError instances), so a code
  // that reaches us wrapped or re-thrown still gets its plain sentence.
  const rawCode =
    typeof error === "object" && error !== null && "code" in error
      ? (error as { code: unknown }).code
      : undefined;
  if (typeof rawCode === "string" && CODE_TO_ONBOARDING_KEY[rawCode]) {
    return CODE_TO_ONBOARDING_KEY[rawCode];
  }
  if (error instanceof ApiError) {
    const classified = classifyVendorError(error);
    if (classified.kind !== "unknown") {
      return vendorErrorMessageKey(error, "onboarding");
    }
  }
  if (error instanceof Error) {
    if (error.message === "Signed upload failed" || error.message.includes("private bucket")) {
      return "onboarding.kyc.uploadFailed";
    }
    if (error.message === "Onboarding upload is no longer available") {
      return "onboarding.kyc.uploadFailed";
    }
  }
  return FALLBACK_BY_SCOPE[scope];
}
