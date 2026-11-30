import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { resolveVendorOffersError } from "./offer-errors";

describe("resolveVendorOffersError", () => {
  const t = (key: string) => `t:${key}`;
  const has = (key: string) => key.startsWith("errors.");

  it("maps vendor.offers.errors.openServiceBookings", () => {
    const err = new ApiError("offers.open_service_bookings", "x", {
      status: 409,
      details: { message_key: "vendor.offers.errors.openServiceBookings" },
    });
    expect(resolveVendorOffersError(t, has, err, "errors.saveFailed")).toBe(
      "t:errors.openServiceBookings",
    );
  });

  it("maps overrideReasonRequired by API code", () => {
    const err = new ApiError("offers.override_reason_required", "x", { status: 400 });
    expect(resolveVendorOffersError(t, has, err, "errors.saveFailed")).toBe(
      "t:errors.overrideReasonRequired",
    );
  });
});
