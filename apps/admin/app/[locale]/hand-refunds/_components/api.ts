"use client";

import { createApiClient } from "@vergeo/config";

import { getBrowserAccessToken } from "../../../../lib/access-token";
import { getApiBaseUrl } from "../../../../lib/api-base-url";

export const handRefundsApi = createApiClient({
  baseUrl: getApiBaseUrl(),
  getToken: getBrowserAccessToken,
});

export type HandRefundItem = {
  id: string;
  order_id: string;
  customer_id: string;
  item_title: string | null;
  item_qty: number;
  refund_ngwee: number;
  created_at: string;
  updated_at: string;
};

export type HandRefundBody = {
  amount_ngwee: number;
  reference: string;
  refunded_on: string;
  momo_number: string;
};
