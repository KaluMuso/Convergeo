"use client";

import { createApiClient } from "@vergeo/config";

import { getBrowserAccessToken } from "../../../lib/access-token";
import { getApiBaseUrl } from "../../../lib/api-base-url";

/** Resolves the API base on each call so a stale module-level URL cannot strand fetches. */
export const dashboardApi = {
  request<T>(path: string, init?: RequestInit): Promise<T> {
    return createApiClient({
      baseUrl: getApiBaseUrl(),
      getToken: getBrowserAccessToken,
    }).request<T>(path, init);
  },
};

export type OrdersByStatus = {
  placed: number;
  confirmed: number;
  processing: number;
  ready: number;
  shipped: number;
  delivered: number;
  completed: number;
  cancelled: number;
};

export type PayoutLiabilities = {
  escrow_held_ngwee: number;
  released_unpaid_ngwee: number;
  total_ngwee: number;
};

export type ReconciliationTile = {
  status: string;
  report_id: string | null;
  report_date: string | null;
  has_mismatch: boolean;
  provenance?: string;
  evidence_state?: string;
  version_number?: number | null;
  provider_account_id?: string | null;
  currency?: string | null;
  certifiable?: boolean;
  source_version?: string | null;
  input_fingerprint?: string | null;
  discrepancies?: Record<string, unknown>;
  caveat_notes?: string[];
  unmatched_payments?: UnmatchedPayment[];
  provider_ledger_balance_ngwee?: number | null;
  provider_available_balance_ngwee?: number | null;
};

export type UnmatchedPayment = {
  side: "lenco" | "ledger";
  amount_ngwee: number | null;
  date: string | null;
  reference: string;
  reason: string;
};

export type CatalogCounts = {
  vendors: number;
  listings: number;
  products: number;
};

export type AiUsageTile = {
  data_available: boolean;
  flagged: boolean;
  killed?: boolean;
  spend_usd: number | null;
  cap_usd: number;
};

export type FunnelSnapshot = {
  checkout_started: number;
  checkout_completed: number;
  orders_placed: number;
  orders_completed: number;
};

export type DashboardData = {
  gmv_ngwee: number;
  orders_by_status: OrdersByStatus;
  /** Null when the caller lacks finance.read / finance.operate (D3). */
  payout_liabilities: PayoutLiabilities | null;
  reconciliation: ReconciliationTile | null;
  /** False when the finance tiles were withheld for this caller. */
  finance_visible?: boolean;
  counts: CatalogCounts;
  ai_usage: AiUsageTile;
  funnel: FunnelSnapshot;
  cached_at: string;
};
