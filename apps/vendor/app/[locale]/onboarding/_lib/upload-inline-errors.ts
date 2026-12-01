import type { KycImageValidationProblem } from "./kyc-image";

/** Client KYC codes plus the admin rejection template used for copy only. */
export type KycUploadInlineErrorCode =
  KycImageValidationProblem | "encode_failed" | "blurry_document";

export const KYC_INLINE_ERROR_KEY: Record<KycUploadInlineErrorCode, string> = {
  invalid_type: "onboarding.kyc.errors.invalid_type",
  too_large: "onboarding.kyc.errors.too_large",
  encode_failed: "onboarding.kyc.errors.encode_failed",
  blurry_document: "onboarding.kyc.errors.blurry_document",
};

export function resolveKycInlineErrorCode(message: string): KycUploadInlineErrorCode | null {
  if (message === "invalid_type" || message === "too_large" || message === "encode_failed") {
    return message;
  }
  if (message === "blurry_document") {
    return "blurry_document";
  }
  return null;
}
