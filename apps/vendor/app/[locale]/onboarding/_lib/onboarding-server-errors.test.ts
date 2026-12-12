import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { onboardingErrorMessageKey } from "./onboarding-server-errors";

describe("onboardingErrorMessageKey", () => {
  it("maps known API codes to onboarding error keys", () => {
    expect(
      onboardingErrorMessageKey(new ApiError("validation_error", "bad", { status: 422 }), "save"),
    ).toBe("onboarding.errors.validationFailed");
    expect(
      onboardingErrorMessageKey(
        new ApiError("momo_account_not_found", "missing", { status: 422 }),
        "submit",
      ),
    ).toBe("onboarding.errors.momoNotFound");
    expect(
      onboardingErrorMessageKey(new ApiError("file_too_large", "big", { status: 413 }), "upload"),
    ).toBe("onboarding.errors.fileTooLarge");
  });

  it("maps auth failures through vendor error keys", () => {
    expect(
      onboardingErrorMessageKey(new ApiError("unauthenticated", "nope", { status: 401 }), "load"),
    ).toBe("onboarding.errors.authRequired");
  });

  it("never returns a raw API code as the message key", () => {
    const key = onboardingErrorMessageKey(
      new ApiError("mystery_code_xyz", "detail", { status: 500 }),
      "load",
    );
    expect(key.startsWith("onboarding.")).toBe(true);
    expect(key).not.toContain("mystery_code");
  });

  it("maps signed upload failures to upload copy", () => {
    expect(onboardingErrorMessageKey(new Error("Signed upload failed"), "upload")).toBe(
      "onboarding.kyc.uploadFailed",
    );
  });
});
