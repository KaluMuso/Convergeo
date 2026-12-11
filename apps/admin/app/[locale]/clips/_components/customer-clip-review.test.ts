import { describe, expect, it } from "vitest";

import {
  canApproveCustomerClip,
  canRejectCustomerClip,
  canTakeDownCustomerClip,
  customerDecisionErrorKey,
} from "./customer-clip-review";

describe("canApproveCustomerClip", () => {
  it("allows approving a pending clip whose media is ready", () => {
    expect(canApproveCustomerClip({ status: "pending", media_ready: true })).toBe(true);
  });

  it("refuses a clip whose media is not ready", () => {
    expect(canApproveCustomerClip({ status: "pending", media_ready: false })).toBe(false);
  });

  it("refuses any status other than pending", () => {
    for (const status of ["draft", "screening", "published", "rejected", "taken_down"]) {
      expect(canApproveCustomerClip({ status, media_ready: true })).toBe(false);
    }
  });
});

describe("canRejectCustomerClip", () => {
  it("requires a reason", () => {
    const clip = { status: "pending", media_ready: true };
    expect(canRejectCustomerClip(clip, "")).toBe(false);
    expect(canRejectCustomerClip(clip, "policy")).toBe(true);
  });

  it("does not offer rejecting terminal clips", () => {
    expect(canRejectCustomerClip({ status: "rejected", media_ready: true }, "x")).toBe(false);
    expect(canRejectCustomerClip({ status: "taken_down", media_ready: true }, "x")).toBe(false);
  });
});

describe("canTakeDownCustomerClip", () => {
  it("applies only to a published clip with a reason", () => {
    expect(canTakeDownCustomerClip({ status: "published", media_ready: true }, "unsafe")).toBe(
      true,
    );
    expect(canTakeDownCustomerClip({ status: "published", media_ready: true }, " ")).toBe(false);
    expect(canTakeDownCustomerClip({ status: "pending", media_ready: true }, "unsafe")).toBe(false);
  });
});

describe("customerDecisionErrorKey", () => {
  it("maps known API codes to action message keys", () => {
    expect(customerDecisionErrorKey("customer_clip_transition_conflict")).toBe("conflict");
    expect(customerDecisionErrorKey("customer_clip_media_not_ready")).toBe("mediaNotReady");
    expect(customerDecisionErrorKey(undefined)).toBe("failed");
  });
});
