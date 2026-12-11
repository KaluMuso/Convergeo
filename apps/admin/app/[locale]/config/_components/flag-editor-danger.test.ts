import { describe, expect, it } from "vitest";

import { isDangerousFeatureFlag } from "./flag-editor-danger";

describe("isDangerousFeatureFlag", () => {
  it.each(["checkout_unverified_contact_phone", "payout_auto_enabled", "vertical_events"])(
    "marks %s as dangerous",
    (flag) => {
      expect(isDangerousFeatureFlag(flag)).toBe(true);
    },
  );

  it.each(["clips", "public_launch", "web_push"])("marks %s as safe", (flag) => {
    expect(isDangerousFeatureFlag(flag)).toBe(false);
  });
});
