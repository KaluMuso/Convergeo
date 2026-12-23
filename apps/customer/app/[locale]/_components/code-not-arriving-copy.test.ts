import { describe, expect, it } from "vitest";

import enAuth from "../../../../../packages/i18n/messages/en/auth.json";
import enCheckout from "../../../../../packages/i18n/messages/en/checkout.json";
import frAuth from "../../../../../packages/i18n/messages/fr/auth.json";
import frCheckout from "../../../../../packages/i18n/messages/fr/checkout.json";
import zhAuth from "../../../../../packages/i18n/messages/zh/auth.json";
import zhCheckout from "../../../../../packages/i18n/messages/zh/checkout.json";

describe("code-not-arriving hint", () => {
  it("names the resend button through a placeholder, never a copy of its label", () => {
    const hints = [
      enAuth.otp,
      frAuth.otp,
      zhAuth.otp,
      enCheckout.checkout.contact,
      frCheckout.checkout.contact,
      zhCheckout.checkout.contact,
    ].map((messages) => messages.sayHiHint);

    for (const hint of hints) {
      expect(hint).toContain("{resend}");
    }
  });
});
