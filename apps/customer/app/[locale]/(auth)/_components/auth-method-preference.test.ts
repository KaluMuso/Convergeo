// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";

import { persistAuthMethod, resolveAuthSigninMethod } from "./auth-method-preference";

describe("resolveAuthSigninMethod", () => {
  afterEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/en/login");
  });

  it("forces email when phone OTP is off regardless of query or storage", () => {
    window.history.replaceState({}, "", "/en/login?method=phone");
    window.localStorage.setItem("vergeo5_auth_signin_method", "phone");

    expect(resolveAuthSigninMethod({ otpEnabled: false })).toBe("email");
  });

  it("honours ?method=phone when OTP is on", () => {
    window.history.replaceState({}, "", "/en/login?method=phone");
    expect(resolveAuthSigninMethod({ otpEnabled: true })).toBe("phone");
  });

  it("honours stored preference when OTP is on and query is absent", () => {
    persistAuthMethod("email");
    expect(resolveAuthSigninMethod({ otpEnabled: true })).toBe("email");
  });
});
