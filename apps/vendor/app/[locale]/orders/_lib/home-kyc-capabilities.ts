import { canUseWholesaleCapabilities, isAuditableApproved } from "../../_lib/kyc-integrity";

import type { KycApplication } from "../../onboarding/_lib/types";
import type { VendorHomeKycCapabilities } from "../_components/home-modules/vendor-home-modules";

/** Map KYC status onto home module gates (UI-only; mirrors GET /kyc/status capabilities). */
export function homeKycCapabilitiesFromApplication(
  kyc: KycApplication | null,
): VendorHomeKycCapabilities {
  if (!kyc) {
    return { wholesale: false, organiseEvents: false };
  }
  const integrity = {
    kyc_tier: kyc.kyc_tier,
    kyc_status: kyc.kyc_status,
    kyc_record_id: kyc.kyc_record_id,
    kyc_record_status: kyc.kyc_record_status,
  };
  const wholesale =
    kyc.capabilities.wholesale ||
    (isAuditableApproved(integrity) && canUseWholesaleCapabilities(integrity));
  return {
    wholesale,
    organiseEvents: kyc.capabilities.organise_events,
  };
}
