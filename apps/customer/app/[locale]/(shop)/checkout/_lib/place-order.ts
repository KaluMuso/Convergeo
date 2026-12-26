import { ApiError, createApiClient } from "@vergeo/config";

import type { ReviewPayment } from "../_components/step-review";

export type PlaceOrderGroup = {
  vendor_id: string;
  fulfilment: "delivery" | "pickup";
  delivery_zone: string | null;
  delivery_fee_ngwee: number;
  subtotal_ngwee: number;
};

export type PlaceOrderInput = {
  locale: string;
  accessToken: string;
  apiBaseUrl: string;
  sessionId: string;
  payment: ReviewPayment;
  groups: PlaceOrderGroup[];
  addressId?: string | null;
  idempotencyKey: string;
  navigate: (href: string) => void;
};

export type CreateOrderResponse = {
  checkout_group_id: string;
  idempotency_key: string;
  status: string;
  total_ngwee: number;
  replayed: boolean;
};

export type CardSessionResponse = {
  payment_id: string;
  checkout_group_id: string;
};

/**
 * Authoritative place-order: POST /orders then kick off MoMo/card or land on COD pending.
 * Does not invent totals — groups come from the fulfilment step response.
 */
export async function placeOrder(input: PlaceOrderInput): Promise<CreateOrderResponse> {
  const client = createApiClient({
    baseUrl: input.apiBaseUrl,
    getToken: () => input.accessToken,
  });

  const created = await client.request<CreateOrderResponse>("/orders", {
    method: "POST",
    body: JSON.stringify({
      session_id: input.sessionId,
      idempotency_key: input.idempotencyKey,
      method: input.payment.method,
      rail: input.payment.rail,
      payer_number: input.payment.payer_number,
      address_id: input.addressId ?? null,
      groups: input.groups,
    }),
  });

  const pendingHref = `/${input.locale}/checkout/pending/${encodeURIComponent(created.checkout_group_id)}`;

  if (input.payment.method === "cod") {
    input.navigate(pendingHref);
    return created;
  }

  if (input.payment.method === "card") {
    const card = await client.request<CardSessionResponse>("/payments/card/session", {
      method: "POST",
      body: JSON.stringify({ checkout_group_id: created.checkout_group_id }),
    });
    input.navigate(`/${input.locale}/checkout/card/${encodeURIComponent(card.payment_id)}`);
    return created;
  }

  // MoMo: first push via /payments/retry (creates payment when none exists).
  await client.request("/payments/retry", {
    method: "POST",
    body: JSON.stringify({
      checkout_group_id: created.checkout_group_id,
      payer_number: input.payment.payer_number,
      rail: input.payment.rail ?? "mtn",
    }),
  });
  input.navigate(pendingHref);
  return created;
}

/** Cart-page notices the cart knows how to explain (`?notice=`). */
export type CartNotice = "reservation_expired" | "stock_unavailable";

/**
 * What the buyer can do about a failed place-order. The API's `message` is
 * developer English, so it is never shown: every outcome maps to copy that
 * exists in each locale.
 */
export type PlaceOrderFailure =
  | { kind: "return_to_cart"; notice: CartNotice }
  | { kind: "cod_ineligible" }
  | { kind: "cod_open_order" }
  | { kind: "cod_open_cap" }
  | { kind: "cod_strikes" }
  | { kind: "cod_phone_required" }
  | {
      kind: "pilot_limit";
      limit: PilotLimitKind;
      limitNgwee?: number;
      remainingNgwee?: number;
    }
  | { kind: "redo_fulfilment" }
  | { kind: "unavailable" };

/** Which pilot spending limit refused the order. */
export type PilotLimitKind = "order" | "daily_customer" | "daily_platform";

const PILOT_LIMITS: Record<string, PilotLimitKind> = {
  "checkout.pilot_order_limit": "order",
  "checkout.pilot_daily_limit_customer": "daily_customer",
  "checkout.pilot_daily_limit_platform": "daily_platform",
};

function ngwee(value: unknown): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

/** Codes where the cart is stale and only a fresh checkout can succeed. */
const RETURN_TO_CART: Record<string, CartNotice> = {
  "checkout.reservation_expired": "reservation_expired",
  "checkout.stock_unavailable": "stock_unavailable",
  "checkout.cart_changed": "stock_unavailable",
  "checkout.cart_empty": "stock_unavailable",
  "orders.totals_mismatch": "stock_unavailable",
  "orders.invalid_cart_line": "stock_unavailable",
  "orders.invalid_vendor_groups": "stock_unavailable",
  "cart.variant_out_of_stock": "stock_unavailable",
  "cart.variant_unavailable": "stock_unavailable",
};

export function classifyPlaceOrderError(error: unknown): PlaceOrderFailure {
  if (!(error instanceof ApiError)) return { kind: "unavailable" };
  const notice = RETURN_TO_CART[error.code];
  if (notice) return { kind: "return_to_cart", notice };
  if (error.code === "checkout.cod_ineligible") return { kind: "cod_ineligible" };
  // Pilot: one open cash order per account.
  if (error.code === "checkout.cod_open_order_limit") return { kind: "cod_open_order" };
  // The account and its phones: open cash total, refused orders, no phone to call.
  if (error.code === "checkout.cod_open_cap") return { kind: "cod_open_cap" };
  if (error.code === "checkout.cod_disabled_strikes") return { kind: "cod_strikes" };
  if (error.code === "checkout.cod_phone_required") return { kind: "cod_phone_required" };
  const pilotLimit = PILOT_LIMITS[error.code];
  if (pilotLimit) {
    return {
      kind: "pilot_limit",
      limit: pilotLimit,
      limitNgwee: ngwee(error.details.limit_ngwee),
      remainingNgwee: ngwee(error.details.remaining_ngwee),
    };
  }
  // The server re-prices from the delivery/pickup choices it recorded; when
  // those are missing or no longer match, only redoing that step can succeed.
  if (
    error.code === "orders.fulfilment_not_confirmed" ||
    error.code === "orders.fulfilment_mismatch"
  ) {
    return { kind: "redo_fulfilment" };
  }
  return { kind: "unavailable" };
}
