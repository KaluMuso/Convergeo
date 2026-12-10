import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { taxIdsErrorKey } from "./errors";

function apiMessageKey(messageKey: string, status = 403): ApiError {
  return new ApiError("forbidden", "denied", {
    status,
    details: { message_key: messageKey },
  });
}

describe("taxIdsErrorKey", () => {
  it("maps vendor.taxIds.errors message keys", () => {
    expect(
      taxIdsErrorKey(apiMessageKey("vendor.taxIds.errors.notOwner"), "taxIds.errors.saveFailed"),
    ).toBe("taxIds.errors.notOwner");
    expect(
      taxIdsErrorKey(apiMessageKey("vendor.taxIds.errors.noBusiness"), "taxIds.errors.saveFailed"),
    ).toBe("taxIds.errors.noBusiness");
    expect(
      taxIdsErrorKey(
        apiMessageKey("vendor.taxIds.errors.orderNotPaid", 422),
        "taxIds.errors.saveFailed",
      ),
    ).toBe("taxIds.errors.orderNotPaid");
  });

  it("falls back to unavailable on 503 without a recognised key", () => {
    expect(
      taxIdsErrorKey(new ApiError("down", "down", { status: 503 }), "taxIds.errors.loadFailed"),
    ).toBe("taxIds.errors.unavailable");
  });

  it("uses the fallback for unrelated errors", () => {
    expect(taxIdsErrorKey(new Error("network"), "taxIds.errors.saveFailed")).toBe(
      "taxIds.errors.saveFailed",
    );
  });
});
