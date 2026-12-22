import type { KycApplication } from "../../onboarding/_lib/types";
import type { VendorHomeKycCapabilities } from "../_components/home-modules/vendor-home-modules";

/** Map KYC status onto home module gates (UI-only; mirrors GET /kyc/status capabilities). */
export function homeKycCapabilitiesFromApplication(
  kyc: KycApplication | null,
): VendorHomeKycCapabilities {
  if (!kyc) {
    return { wholesale: false, organiseEvents: false };
  }
  return {
    // Trust the API: an explicit false (e.g. compliance-suspended vendor) must stay false.
    wholesale: kyc.capabilities.wholesale,
    organiseEvents: kyc.capabilities.organise_events,
  };
}
