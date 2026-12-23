import { describe, expect, it } from "vitest";

import { profilePhoneEditEnabled } from "./profile-phone-gate";

describe("profilePhoneEditEnabled", () => {
  it("is off when unset", () => {
    expect(profilePhoneEditEnabled({})).toBe(false);
  });
  it.each(["", "false", "TRUE", "1", "yes", " true"])("fails closed for %j", (value) => {
    expect(profilePhoneEditEnabled({ PROFILE_PHONE_EDIT_ENABLED: value })).toBe(false);
  });
  it("is on only for the exact string true", () => {
    expect(profilePhoneEditEnabled({ PROFILE_PHONE_EDIT_ENABLED: "true" })).toBe(true);
  });
});
