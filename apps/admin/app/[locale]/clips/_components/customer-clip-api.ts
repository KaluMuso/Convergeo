"use client";

import { createApiClient } from "@vergeo/config";

import { getBrowserAccessToken } from "../../../../lib/access-token";
import { getApiBaseUrl } from "../../../../lib/api-base-url";

import type { ClipActionResult, ReportItem } from "./api";

const customerClipsClient = createApiClient({
  baseUrl: getApiBaseUrl(),
  getToken: getBrowserAccessToken,
});

export type CustomerClipQueueItem = {
  clip_id: string;
  user_id: string;
  author_label: string | null;
  status: string;
  caption: string | null;
  poster_url: string | null;
  duration_s: number | null;
  created_at: string | null;
  age_hours: number;
  sla_breached: boolean;
  strike_count: number;
  media_ready: boolean;
};

export type CustomerClipDetail = {
  clip_id: string;
  user_id: string;
  author_label: string | null;
  status: string;
  caption: string | null;
  duration_s: number | null;
  poster_url: string | null;
  preview_urls: Record<string, string>;
  preview_expires_in_s: number;
  media_ready: boolean;
  media_problems: string[];
  screen_verdict: string;
  report_count: number;
  strike_count: number;
  rejection_reason: string | null;
};

export type CustomerClipReportItem = ReportItem;

export type CustomerClipCostSummary = {
  month_key: string;
  spend_usd_micros: number;
  cap_usd_micros: number;
  headroom_usd_micros: number;
  uploads_paused: boolean;
};

/** Typed admin client for shopper clips (M17 slice 3). Endpoints land in clips-customer-api. */
export const adminCustomerClipsApi = {
  // TODO(clips-api): GET /admin/customer-clips?status=pending
  queue(status = "pending"): Promise<{ items: CustomerClipQueueItem[] }> {
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    return customerClipsClient.request<{ items: CustomerClipQueueItem[] }>(
      `/admin/customer-clips${query}`,
    );
  },
  // TODO(clips-api): GET /admin/customer-clips/{id}
  detail(clipId: string): Promise<CustomerClipDetail> {
    return customerClipsClient.request<CustomerClipDetail>(
      `/admin/customer-clips/${encodeURIComponent(clipId)}`,
    );
  },
  // TODO(clips-api): POST /admin/customer-clips/{id}/approve
  approve(clipId: string): Promise<ClipActionResult> {
    return customerClipsClient.request<ClipActionResult>(
      `/admin/customer-clips/${encodeURIComponent(clipId)}/approve`,
      { method: "POST" },
    );
  },
  // TODO(clips-api): POST /admin/customer-clips/{id}/reject
  reject(clipId: string, reason: string): Promise<ClipActionResult> {
    return customerClipsClient.request<ClipActionResult>(
      `/admin/customer-clips/${encodeURIComponent(clipId)}/reject`,
      { method: "POST", body: JSON.stringify({ reason }) },
    );
  },
  // TODO(clips-api): POST /admin/customer-clips/{id}/takedown
  takedown(clipId: string, reason: string): Promise<ClipActionResult> {
    return customerClipsClient.request<ClipActionResult>(
      `/admin/customer-clips/${encodeURIComponent(clipId)}/takedown`,
      { method: "POST", body: JSON.stringify({ reason }) },
    );
  },
  // TODO(clips-api): GET /admin/customer-clips/reports
  reports(): Promise<{ items: CustomerClipReportItem[] }> {
    return customerClipsClient.request<{ items: CustomerClipReportItem[] }>(
      "/admin/customer-clips/reports",
    );
  },
  // TODO(clips-api): POST /admin/customer-clips/reports/{id}/dismiss
  dismissReport(reportId: string, note?: string) {
    return customerClipsClient.request<{ report_id: string; outcome: string }>(
      `/admin/customer-clips/reports/${encodeURIComponent(reportId)}/dismiss`,
      { method: "POST", body: JSON.stringify({ note: note ?? null }) },
    );
  },
  // TODO(clips-api): POST /admin/customer-clips/reports/{id}/uphold
  upholdReport(reportId: string, note?: string) {
    return customerClipsClient.request<{
      report_id: string;
      outcome: string;
      author_suspended?: boolean;
    }>(`/admin/customer-clips/reports/${encodeURIComponent(reportId)}/uphold`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? null }),
    });
  },
  // TODO(clips-api): GET /admin/customer-clips/cost (micro-USD spend vs clip_customer_monthly_cap_usd)
  costSummary(): Promise<CustomerClipCostSummary> {
    return customerClipsClient.request<CustomerClipCostSummary>("/admin/customer-clips/cost");
  },
};
