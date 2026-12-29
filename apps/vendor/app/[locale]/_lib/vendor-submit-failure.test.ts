import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import {
  vendorRequestNeverReachedServer,
  vendorSubmitFailureMessage,
} from "./vendor-submit-failure";

const labels = {
  network: "network",
  serverFallback: "server",
};

describe("vendorRequestNeverReachedServer", () => {
  it("is true only for transport failures", () => {
    expect(vendorRequestNeverReachedServer(new ApiError("network_error", "x", { status: 0 }))).toBe(
      true,
    );
    expect(vendorRequestNeverReachedServer(new TypeError("Failed to fetch"))).toBe(true);
    expect(
      vendorRequestNeverReachedServer(new ApiError("internal_error", "x", { status: 500 })),
    ).toBe(false);
  });
});

describe("vendorSubmitFailureMessage", () => {
  it("blames the network only when the request never reached the server", () => {
    expect(
      vendorSubmitFailureMessage(new ApiError("network_error", "x", { status: 0 }), labels),
    ).toBe("network");
    expect(vendorSubmitFailureMessage(new TypeError("fetch failed"), labels)).toBe("network");
  });

  it("ignores the API sentence and falls back when no message key is shipped", () => {
    const error = new ApiError("listing_cap_exceeded", "Plan limit reached.", { status: 403 });
    expect(vendorSubmitFailureMessage(error, labels)).toBe("server");
  });

  it("falls back when the server sent no usable reason", () => {
    const error = new ApiError("unknown", "", { status: 500 });
    expect(vendorSubmitFailureMessage(error, labels)).toBe("server");
  });

  it("maps vendor message keys through translateVendorKey", () => {
    const error = new ApiError("conflict", "stale", {
      status: 409,
      details: { message_key: "vendor.orders.errors.invalidTransition" },
    });
    const message = vendorSubmitFailureMessage(error, {
      ...labels,
      translateVendorKey: (key) =>
        key === "orders.errors.invalidTransition" ? "changed" : undefined,
    });
    expect(message).toBe("changed");
  });
});
