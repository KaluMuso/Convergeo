import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import {
  buildAdminPauseBody,
  isOpenServiceBookingsConflict,
  resolveAdminOffersError,
} from "./offer-pause";

describe("buildAdminPauseBody", () => {
  it("blocks force-pause when the override reason is blank", () => {
    expect(buildAdminPauseBody(true, "note", true, "   ")).toEqual({
      ok: false,
      messageKey: "errors.overrideReasonRequired",
    });
  });

  it("sends force and reason when force-pause is valid", () => {
    expect(buildAdminPauseBody(true, "  note  ", true, " fraud ")).toEqual({
      ok: true,
      body: { note: "note", force: true, reason: "fraud" },
    });
  });

  it("omits force fields for a normal pause", () => {
    expect(buildAdminPauseBody(true, "ops", false, "")).toEqual({
      ok: true,
      body: { note: "ops" },
    });
  });
});

describe("resolveAdminOffersError", () => {
  const t = (key: string) => `t:${key}`;
  const has = (key: string) =>
    key === "errors.openServiceBookings" || key === "errors.overrideReasonRequired";

  it("maps overrideReasonRequired from the API code", () => {
    const err = new ApiError("offers.override_reason_required", "x", { status: 400 });
    expect(resolveAdminOffersError(t, has, err, "actions.failure")).toBe(
      "t:errors.overrideReasonRequired",
    );
  });

  it("detects open service booking conflicts", () => {
    expect(
      isOpenServiceBookingsConflict(
        new ApiError("offers.open_service_bookings", "x", { status: 409 }),
      ),
    ).toBe(true);
  });
});
