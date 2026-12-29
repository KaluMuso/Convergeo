import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { orderActionUsedNetworkOnlyBlame, vendorOrderActionError } from "./order-action-error";

const base = {
  network: "Check connection",
  serverFallback: "Our side",
  cashPhoneUnconfirmed: "phone",
  forbidden: "forbidden",
  translateVendorKey: (key: string) =>
    key === "orders.errors.invalidTransition" ? "Order changed" : undefined,
};

describe("vendorOrderActionError", () => {
  it("marks a stale order and uses the refresh copy", () => {
    const result = vendorOrderActionError(
      new ApiError("order_invalid_transition", "stale", { status: 409 }),
      base,
    );
    expect(result.stale).toBe(true);
    expect(result.message).toBe("Order changed");
  });

  it("does not blame the internet when the server refused confirm", () => {
    const result = vendorOrderActionError(
      new ApiError("internal_error", "Queue busy", { status: 500 }),
      base,
    );
    expect(result.message).toBe("Queue busy");
    expect(
      orderActionUsedNetworkOnlyBlame(
        new ApiError("internal_error", "Queue busy", { status: 500 }),
        result.message,
        base.network,
      ),
    ).toBe(false);
  });

  it("blames the connection only when the request never completed", () => {
    const err = new ApiError("network_error", "x", { status: 0 });
    const result = vendorOrderActionError(err, base);
    expect(result.message).toBe("Check connection");
    expect(orderActionUsedNetworkOnlyBlame(err, result.message, base.network)).toBe(true);
  });
});
