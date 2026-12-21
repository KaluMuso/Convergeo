import { describe, expect, it } from "vitest";

import { ApiError } from "./api-client";
import {
  API_ERROR_KEYS,
  apiErrorKey,
  apiErrorMessages,
  apiErrorSentence,
} from "./api-error-message";

const bag = apiErrorMessages((key) => `msg:${key}`);
const err = (code: string, status = 422) => new ApiError(code, "raw api message", { status });

describe("apiErrorKey", () => {
  it("maps money and photo codes", () => {
    expect(apiErrorKey(err("payments_disabled"))).toBe("paymentsDisabled");
    expect(apiErrorKey(err("payout_method_name_mismatch"))).toBe("payoutMethodNameMismatch");
    expect(apiErrorKey(err("image_limit_reached"))).toBe("imageLimitReached");
    expect(apiErrorKey(err("invalid_compare_at"))).toBe("compareAtTooHigh");
  });
  it("falls back by status", () => {
    expect(apiErrorKey(new ApiError("network_error", "x", { status: 0 }))).toBe("network");
    expect(apiErrorKey(err("whatever", 401))).toBe("signedOut");
    expect(apiErrorKey(err("whatever", 403))).toBe("forbidden");
    expect(apiErrorKey(err("whatever", 429))).toBe("rateLimited");
    expect(apiErrorKey(err("whatever", 503))).toBe("server");
  });
  it("returns null for unknown 4xx and non-API errors", () => {
    expect(apiErrorKey(err("odd_code", 422))).toBeNull();
    expect(apiErrorKey(new Error("boom"))).toBeNull();
    expect(apiErrorKey("string")).toBeNull();
  });
});

describe("apiErrorSentence", () => {
  it("never leaks the raw API message", () => {
    expect(apiErrorSentence(err("payment.not_payable"), bag)).toBe("msg:apiErrors.notPayable");
    expect(apiErrorSentence(err("odd_code"), bag)).toBeNull();
  });
  it("returns null when the screen has no bag entry", () => {
    expect(apiErrorSentence(err("payments_disabled"), {})).toBeNull();
  });
});

describe("message bag", () => {
  it("covers every key", () => {
    expect(Object.keys(bag).sort()).toEqual([...API_ERROR_KEYS].sort());
  });
});
