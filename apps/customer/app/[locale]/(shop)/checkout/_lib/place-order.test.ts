import { ApiError } from "@vergeo/config";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { classifyPlaceOrderError, placeOrder } from "./place-order";

const request = vi.fn();

vi.mock("@vergeo/config", async () => {
  const actual = await vi.importActual<typeof import("@vergeo/config")>("@vergeo/config");
  return {
    ...actual,
    createApiClient: () => ({ request }),
  };
});

describe("placeOrder", () => {
  beforeEach(() => {
    request.mockReset();
  });

  it("creates order then retries MoMo push", async () => {
    const navigate = vi.fn();
    request
      .mockResolvedValueOnce({
        checkout_group_id: "grp-1",
        idempotency_key: "idem-1",
        status: "pending_payment",
        total_ngwee: 10_000,
        replayed: false,
      })
      .mockResolvedValueOnce({ ok: true });

    await placeOrder({
      locale: "en",
      accessToken: "tok",
      apiBaseUrl: "https://api.example",
      sessionId: "sess-1",
      payment: { method: "momo", rail: "mtn", payer_number: "+260971234567" },
      groups: [
        {
          vendor_id: "v1",
          fulfilment: "delivery",
          delivery_zone: "lusaka_central",
          delivery_fee_ngwee: 0,
          subtotal_ngwee: 10_000,
        },
      ],
      addressId: "addr-1",
      idempotencyKey: "idem-1",
      navigate,
    });

    expect(request).toHaveBeenNthCalledWith(
      1,
      "/orders",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining("addr-1"),
      }),
    );
    expect(request).toHaveBeenNthCalledWith(
      2,
      "/payments/retry",
      expect.objectContaining({ method: "POST" }),
    );
    expect(navigate).toHaveBeenCalledWith("/en/checkout/pending/grp-1");
  });
});

describe("classifyPlaceOrderError", () => {
  it("sends the buyer back to the cart when the stock hold lapsed", () => {
    expect(
      classifyPlaceOrderError(
        new ApiError("checkout.reservation_expired", "Your reservation has expired", {
          status: 410,
        }),
      ),
    ).toEqual({ kind: "return_to_cart", notice: "reservation_expired" });
  });

  it.each([
    "checkout.cart_changed",
    "checkout.stock_unavailable",
    "orders.totals_mismatch",
    "cart.variant_out_of_stock",
    "cart.variant_unavailable",
  ])("sends the buyer back to review a stale cart on %s", (code) => {
    expect(classifyPlaceOrderError(new ApiError(code, "server detail", { status: 409 }))).toEqual({
      kind: "return_to_cart",
      notice: "stock_unavailable",
    });
  });

  it.each(["orders.fulfilment_not_confirmed", "orders.fulfilment_mismatch"])(
    "sends the buyer back to the fulfilment step on %s",
    (code) => {
      expect(classifyPlaceOrderError(new ApiError(code, "server detail", { status: 409 }))).toEqual(
        {
          kind: "redo_fulfilment",
        },
      );
    },
  );

  it("flags a cash-on-delivery rejection so the payment copy can explain it", () => {
    expect(
      classifyPlaceOrderError(
        new ApiError("checkout.cod_ineligible", "Cash on delivery is not available", {
          status: 422,
        }),
      ),
    ).toEqual({ kind: "cod_ineligible" });
  });

  it("flags the pilot one-open-cash-order rule so its own copy is shown", () => {
    expect(
      classifyPlaceOrderError(
        new ApiError("checkout.cod_open_order_limit", "developer English", {
          status: 422,
        }),
      ),
    ).toEqual({ kind: "cod_open_order" });
  });

  it.each([
    ["checkout.cod_open_cap", "cod_open_cap"],
    ["checkout.cod_disabled_strikes", "cod_strikes"],
    ["checkout.cod_phone_required", "cod_phone_required"],
  ])("gives the cash refusal %s its own copy", (code, kind) => {
    expect(
      classifyPlaceOrderError(new ApiError(code, "developer English", { status: 422 })),
    ).toEqual({ kind });
  });

  it("never passes the API's developer English through", () => {
    expect(
      classifyPlaceOrderError(
        new ApiError("first_order_cap_exceeded", "Vendor cap enforcement blocked this action", {
          status: 403,
        }),
      ),
    ).toEqual({ kind: "unavailable" });
    expect(classifyPlaceOrderError(new Error("nope"))).toEqual({
      kind: "unavailable",
    });
  });
});

describe("classifyPlaceOrderError pilot limits", () => {
  it("keeps the amounts of a daily customer limit refusal", () => {
    expect(
      classifyPlaceOrderError(
        new ApiError("checkout.pilot_daily_limit_customer", "developer English", {
          status: 422,
          details: { limit_ngwee: 500_000, remaining_ngwee: 0 },
        }),
      ),
    ).toEqual({
      kind: "pilot_limit",
      limit: "daily_customer",
      limitNgwee: 500_000,
      remainingNgwee: 0,
    });
  });

  it.each([
    ["checkout.pilot_order_limit", "order"],
    ["checkout.pilot_daily_limit_platform", "daily_platform"],
  ])("recognises %s", (code, limit) => {
    expect(classifyPlaceOrderError(new ApiError(code, "x", { status: 422 }))).toMatchObject({
      kind: "pilot_limit",
      limit,
    });
  });
});
