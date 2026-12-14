/**
 * M17 customer clips — API shapes for §3–§8 (`docs/plan/m17-customer-clips.md`).
 * TODO(clips-api): keep aligned with `services/api` when clips-customer-api merges.
 */

export type CustomerClipStatus =
  "draft" | "screening" | "pending" | "published" | "rejected" | "taken_down";

/** Distinct eligibility gates; every failure maps to `customerClips.eligibility.checks.{code}`. */
export type EligibilityCheckCode =
  | "signed_in"
  | "phone_verified"
  | "account_age"
  | "consent_current"
  | "not_suspended"
  | "feature_enabled";

export type CustomerClipEligibility = {
  eligible: boolean;
  guidelines_version: string;
  checks: Partial<Record<EligibilityCheckCode, boolean>>;
  weekly_cap: number;
  remaining_this_week: number;
  window_days: number;
  clips_suspended_until: string | null;
};

export type CustomerClipRendition = {
  url: string;
  width: number | null;
  bytes: number | null;
};

export type CustomerClipPublic = {
  id: string;
  caption: string | null;
  poster_url: string | null;
  duration_s: number | null;
  renditions: Record<string, CustomerClipRendition>;
  published_at: string | null;
};

export type CustomerClipMine = CustomerClipPublic & {
  status: CustomerClipStatus | string;
  rejection_reason: string | null;
  created_at: string;
};

export type CustomerClipMineList = {
  items: CustomerClipMine[];
  weekly_cap: number;
  remaining_this_week: number;
  window_days: number;
};

export type CustomerClipFeedPage = {
  items: CustomerClipPublic[];
  next_cursor: string | null;
};

/** Signed direct-upload parameters from `POST /customer-clips`. */
export type SignedCustomerClipUpload = {
  clip_id: string;
  status: string;
  cloud_name: string;
  api_key: string;
  timestamp: number;
  signature: string;
  folder: string;
  allowed_formats: string;
  max_file_size: number;
  eager: string;
  eager_async: string;
  duration: number;
  public_id?: string | null;
  notification_url?: string | null;
  eager_notification_url?: string | null;
};

export type CustomerClipConsentBody = {
  guidelines_version: string;
  adult_confirmed: true;
};

export type CustomerClipCreateBody = {
  caption?: string | null;
  file_size_bytes: number;
  duration_s?: number;
};

export type CustomerClipReportBody = {
  reason: string;
  details?: string | null;
};

export const LIVE_CUSTOMER_CLIP_STATUSES: ReadonlySet<string> = new Set<CustomerClipStatus>([
  "published",
]);

export const DELETABLE_CUSTOMER_CLIP_STATUSES: ReadonlySet<string> = new Set([
  "draft",
  "pending",
  "screening",
]);
