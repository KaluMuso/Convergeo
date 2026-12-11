"use client";

import { getBrowserAccessToken } from "@vergeo/auth";
import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../lib/api-base-url";

export const coachApi = createApiClient({
  baseUrl: getApiBaseUrl(),
  getToken: getBrowserAccessToken,
});

export const DRAFT_FILTERS = ["pending_review", "approved", "rejected", "sent"] as const;
export type DraftStatus = (typeof DRAFT_FILTERS)[number];
export type DraftDecision = "approve" | "reject";

export type CoachDraft = {
  id: string;
  vendor_id: string;
  vendor_name: string | null;
  owner_user_id: string;
  period_key: string;
  subject: string;
  body_text: string;
  ai_polished: boolean;
  status: DraftStatus;
  stats: Record<string, unknown>;
  created_at: string | null;
};