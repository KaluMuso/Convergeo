"use client";

import { createApiClient } from "@vergeo/config";

import { getBrowserAccessToken } from "../../../../lib/access-token";
import { getApiBaseUrl } from "../../../../lib/api-base-url";

const API_BASE = getApiBaseUrl();

export const ordersApi = createApiClient({
  baseUrl: API_BASE,
  getToken: getBrowserAccessToken,
});

export type OrderSearchItem = {
  id: string;
  status: string;
  fulfilment: string;
  vendor_id: string;
  vendor_display_name: string;
  vendor_slug: string;
  customer_id: string;
  customer_phone: string | null;
  customer_display_name?: string | null;
  total_ngwee?: number;
  created_at: string;
};

export type OrderItem = {
  id: string;
  item_kind: string;
  qty: number;
  unit_price_ngwee: number;
  title_snapshot: string | null;
};

export type Payment = {
  id: string;
  rail: string;
  amount_ngwee: number;
  status: string;
  lenco_reference: string;
  created_at: string;
};

export type LedgerPosting = {
  id: string;
  account_id: string;
  amount_ngwee: number;
};

export type LedgerTransaction = {
  id: string;
  kind: string;
  created_at: string;
  postings: LedgerPosting[];
};

export type TimelineEvent = {
  id: string;
  actor: string | null;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  created_at: string;
};

export type OrderDetail = {
  id: string;
  status: string;
  fulfilment: string;
  cod: boolean;
  cod_phone_confirmed_at: string | null;
  cod_phone_confirmed_by: string | null;
  delivery_fee_ngwee: number;
  checkout_group_id: string;
  vendor_id: string;
  vendor_display_name: string;
  vendor_slug: string;
  customer_id: string;
  customer_phone: string | null;
  /** The number above was typed at checkout because the profile has none. */
  customer_phone_unverified?: boolean;
  /** Cash orders, admins who may confirm only: the number typed at checkout (unverified). */
  checkout_contact_phone?: string | null;
  customer_display_name: string | null;
  created_at: string;
  items: OrderItem[];
  payments: Payment[];
  ledger: LedgerTransaction[];
  /**
   * Cash booking of a delivered cash order. ``incomplete``: the admin can finish it.
   * ``none``: not booked yet; ``blocked_reason`` says why it cannot be booked now.
   */
  cod_booking?: {
    state: string;
    missing: string[];
    collected_by?: string | null;
    blocked_reason?: string | null;
  } | null;
  timeline: TimelineEvent[];
  service_obligations?: ServiceObligation[];
};

export type OrderEvent =
  | "confirm"
  | "reject"
  | "cancel"
  | "start_processing"
  | "ready_for_pickup"
  | "ship"
  | "verify_pickup"
  | "mark_delivered"
  | "confirm_received";

export const MANUAL_ESCROW_CONFIRMATION = "MANUAL ESCROW";

export type ServiceObligation = {
  id: string;
  job_id: string;
  order_id: string;
  checkout_group_id: string;
  leg: string;
  amount_ngwee: number;
  status: string;
  payment_id: string | null;
  can_pay: boolean;
};
