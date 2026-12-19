"use client";

import { createApiClient } from "@vergeo/config";

import { getBrowserAccessToken } from "../../../../lib/access-token";
import { getApiBaseUrl } from "../../../../lib/api-base-url";

const API_BASE = getApiBaseUrl();

export type WhatsappOutboxRow = {
  id: string;
  channel: string;
  template: string | null;
  status: string;
  attempts: number;
  dedupe_key: string;
  order_id: string | null;
  delivery_status: string | null;
  error_reason: string | null;
  created_at: string;
  updated_at: string;
};

export const whatsappOutboxApi = createApiClient({
  baseUrl: API_BASE,
  getToken: getBrowserAccessToken,
});

export function fetchOrderOutbox(orderId: string): Promise<WhatsappOutboxRow[]> {
  const query = new URLSearchParams({ order_id: orderId.trim() });
  return whatsappOutboxApi.request<WhatsappOutboxRow[]>(`/admin/whatsapp/outbox?${query}`);
}
