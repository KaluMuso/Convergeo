import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

export type OrderSummary = {
  id: string;
  vendor_id: string;
  vendor_name: string;
  status: string;
  fulfilment: string;
  cod: boolean;
  paid: boolean;
  payment_mode: "cod" | "prepaid";
  total_ngwee: number;
  item_count: number;
  created_at: string;
  discount_ngwee?: number;
  is_gift?: boolean;
  /** Pay-later (GET /account/orders, PR #1316). */
  awaiting_payment?: boolean;
  pay_by?: string | null;
};

export type CheckoutGroup = {
  checkout_group_id: string;
  created_at: string;
  total_ngwee: number;
  orders: OrderSummary[];
  awaiting_payment_count?: number;
  awaiting_payment_total_ngwee?: number;
  pay_by?: string | null;
};

export type PaymentStatusPayload = {
  checkout_group_id: string;
  payment_id: string | null;
  status: string;
  amount_ngwee: number;
  rail: string | null;
  cod: boolean;
  order_id: string;
  payer_phone: string | null;
};

export type OrderItem = {
  id: string;
  /** `null` when the API could not resolve a name; render the i18n fallback. */
  title: string | null;
  qty: number;
  unit_price_ngwee: number;
  /** Chosen colour/size, snapshotted when the order was placed. */
  variant_options?: Array<{ group: string; value: string }>;
  variant_sku?: string | null;
};

export type TimelineStep = {
  step_key: string;
  state: "completed" | "current" | "upcoming" | "skipped";
  occurred_at: string | null;
  escrow_copy_key: "held" | "released" | "refunded" | "cod" | "none";
};

export type PickupCredentials = {
  qr_token: string | null;
  pin: string | null;
  stub: boolean;
  /** Gift orders: the PIN went to the recipient's phone only. */
  sent_to_recipient?: boolean;
};

export type InvoiceLink = {
  invoice_id: string | null;
  download_url: string | null;
  stub: boolean;
};

export type OrderDetail = {
  id: string;
  checkout_group_id: string;
  vendor_id: string;
  vendor_name: string;
  status: string;
  fulfilment: string;
  cod: boolean;
  paid: boolean;
  payment_mode: "cod" | "prepaid";
  delivery_fee_ngwee: number;
  subtotal_ngwee: number;
  total_ngwee: number;
  created_at: string;
  items: OrderItem[];
  timeline: TimelineStep[];
  pickup: PickupCredentials | null;
  invoice: InvoiceLink | null;
  related_orders: OrderSummary[];
  /** Coupon discount already taken off total_ngwee. */
  discount_ngwee?: number;
  is_gift?: boolean;
};

export type GiftReceipt = {
  order_id: string;
  vendor_name: string;
  recipient_name: string | null;
  message: string | null;
  fulfilment: string;
  items: {
    title: string | null;
    qty: number;
    variant_options: { group: string; value: string }[];
  }[];
};

export type CourierDeliveryStatus =
  "requested" | "accepted" | "picked_up" | "delivered" | "failed" | "cancelled";

export type CourierDelivery = {
  status: CourierDeliveryStatus;
  courier_name: string;
  courier_reference: string | null;
  cod_amount_ngwee: number;
  timeline: Array<{ status: CourierDeliveryStatus; at: string }>;
  /** Only ever returned to the order owner, and only while the dispatch is in flight. */
  handover_code: string | null;
};

/** Pay at the door (flag `pay_at_door`). Never carries phone numbers or Lenco references. */
export type DoorPaymentState =
  | "not_applicable"
  | "not_at_door"
  | "awaiting_arrival"
  | "awaiting_payment"
  | "pending"
  | "failed"
  | "paid"
  | "cash";

export type DoorPayment = {
  enabled: boolean;
  state: DoorPaymentState;
  amount_ngwee: number;
  arrived: boolean;
  settled_via: "mobile_money" | "cash" | null;
  attempts_used: number;
  attempts_allowed: number;
  latest_failure_reason: string | null;
  can_request: boolean;
};

export type OrderDeliveryResponse = {
  enabled: boolean;
  dispatch: CourierDelivery | null;
};

// Point the invoice link at the real signed download endpoint (M15-P07).
// The API returns a relative stub path (`/account/orders/{id}/invoice`); we lift the
// order id out of it and target the owner-scoped `/invoices/{id}` PDF stream.
export function invoiceDownloadUrl(invoice: InvoiceLink): string | null {
  if (!invoice.download_url) {
    return null;
  }
  const match = invoice.download_url.match(/\/orders\/([^/]+)\/invoice/);
  if (!match) {
    return null;
  }
  return `${getApiBaseUrl()}/invoices/${match[1]}`;
}

export function createOrdersApiClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    listOrders: () => client.request<{ groups: CheckoutGroup[] }>("/account/orders"),
    getPaymentStatus: (checkoutGroupId: string) =>
      client.request<PaymentStatusPayload>(
        `/payments/status?group=${encodeURIComponent(checkoutGroupId)}`,
      ),
    retryPayment: (body: {
      checkout_group_id: string;
      payer_number: string;
      rail: "mtn" | "airtel";
    }) =>
      client.request<{
        checkout_group_id: string;
        payment_id: string;
        status: string;
        order_count: number;
      }>("/payments/retry", { method: "POST", body: JSON.stringify(body) }),
    cancelPaymentAttempt: (checkoutGroupId: string) =>
      client.request<{ checkout_group_id: string; result: "cancelled" }>(
        "/payments/cancel-attempt",
        {
          method: "POST",
          body: JSON.stringify({ checkout_group_id: checkoutGroupId }),
        },
      ),
    getOrder: (orderId: string) => client.request<OrderDetail>(`/account/orders/${orderId}`),
    getGiftReceipt: (orderId: string) =>
      client.request<GiftReceipt>(`/account/orders/${orderId}/gift-receipt`),
    getDelivery: (orderId: string) =>
      client.request<OrderDeliveryResponse>(`/account/orders/${orderId}/delivery`),
    getDoorPayment: (orderId: string) =>
      client.request<DoorPayment>(`/account/orders/${orderId}/door-payment`),
  };
}
