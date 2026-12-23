export const ONBOARDING_STEPS = ["business", "kyc", "review"] as const;

export type OnboardingStepKey = (typeof ONBOARDING_STEPS)[number];

export type KycDocType = "nrc" | "selfie";

export type KycStatus =
  | "draft"
  | "submitted"
  | "under_review"
  | "approved"
  | "rejected"
  | "resubmit"
  | "suspended"
  | "revoked";

export type VendorStatus =
  "draft" | "pending_kyc" | "active" | "suspended" | "suspended_compliance";

export type KycApplication = {
  vendor_id: string;
  vendor_status: VendorStatus;
  /** Raw tier from API — may be orphaned without a record (MR-D02). Prefer helpers. */
  kyc_tier: number | null;
  kyc_status: KycStatus;
  tier: number | null;
  /** Present only when an auditable kyc_records row exists. */
  kyc_record_id: string | null;
  kyc_record_status: string | null;
  business_name: string | null;
  business_category: string | null;
  business_archetype: string | null;
  momo_phone: string | null;
  nrc_path: string | null;
  selfie_path: string | null;
  rejection_reason: string | null;
  rejected_docs: KycDocType[] | null;
  updated_at: string;
  capabilities: {
    wholesale: boolean;
    organise_events: boolean;
    directory_verified: boolean;
  };
};

export type OnboardingDraft = {
  step: number;
  businessName: string;
  businessCategory: string;
  businessArchetype: string;
  legalName: string;
  momoPhone: string;
  nrcPath: string | null;
  selfiePath: string | null;
};

export const BUSINESS_CATEGORIES = [
  "electronics",
  "home",
  "fashion_beauty",
  "services",
  "groceries",
  "other",
] as const;

export type BusinessCategory = (typeof BUSINESS_CATEGORIES)[number];

export const BASE_BUSINESS_ARCHETYPES = [
  "market_trader",
  "registered_retailer",
  "service_professional",
  "manufacturer",
  "importer_wholesaler",
  "event_organiser",
] as const;

/** Offered at onboarding only while the `vendor_business_types` flag is ON. */
export const EXTENDED_BUSINESS_ARCHETYPES = ["transporter", "institution"] as const;

export const BUSINESS_ARCHETYPES = [
  ...BASE_BUSINESS_ARCHETYPES,
  ...EXTENDED_BUSINESS_ARCHETYPES,
] as const;

export type BusinessArchetype = (typeof BUSINESS_ARCHETYPES)[number];

export const LOCAL_STORAGE_KEY = "vergeo5-vendor-onboarding";

// Private Supabase Storage bucket for KYC docs (created in config.toml by
// M12-P02b, which also adds the signed-upload endpoint used by storage.ts).
export const PRIVATE_KYC_BUCKET = "kyc-docs";
