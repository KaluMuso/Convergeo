import { describe, expect, it } from "vitest";

import { homeKycCapabilitiesFromApplication } from "./home-kyc-capabilities";

import type { KycApplication } from "../../onboarding/_lib/types";

const base: KycApplication = {
  vendor_id: "v1",
  vendor_status: "active",
  kyc_tier: 2,
  kyc_status: "approved",
  tier: 2,
  kyc_record_id: "rec-1",
  kyc_record_status: "approved",
  business_name: "Shop",
  business_category: "groceries",
  business_archetype: "importer_wholesaler",
  momo_phone: null,
  nrc_path: "a",
  selfie_path: "b",
  rejection_reason: null,
  rejected_docs: null,
  updated_at: "",
  capabilities: {
    wholesale: true,
    organise_events: true,
    directory_verified: false,
  },
};

describe("homeKycCapabilitiesFromApplication", () => {
  it("passes through API capability flags", () => {
    expect(homeKycCapabilitiesFromApplication(base)).toEqual({
      wholesale: true,
      organiseEvents: true,
    });
  });

  it("keeps an explicit API wholesale denial even with an approved tier-2 record", () => {
    expect(
      homeKycCapabilitiesFromApplication({
        ...base,
        capabilities: { wholesale: false, organise_events: false, directory_verified: false },
      }),
    ).toEqual({ wholesale: false, organiseEvents: false });
  });
});
