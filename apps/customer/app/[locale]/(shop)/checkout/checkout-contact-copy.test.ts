import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const MESSAGES_ROOT = join(import.meta.dirname, "../../../../../../packages/i18n/messages");

const WHATSAPP = /whatsapp/i;

const CONTACT_PLACEHOLDER_SUBTITLE =
  "⚠ You'll get order updates in the app, and by email if your account has one.";

const UNCONDITIONAL_EMAIL_COPY =
  /(?:send|go|arrive|会通过).*(?:by email and in the app|par e-mail et dans l'application|电子邮件和应用内)/i;

type ContactBlock = {
  subtitle?: string;
  needPhone?: string;
  whatsappOptIn?: string;
};

function loadContact(locale: string): ContactBlock {
  const file = JSON.parse(readFileSync(join(MESSAGES_ROOT, locale, "checkout.json"), "utf8")) as {
    checkout?: { contact?: ContactBlock };
  };
  return file.checkout?.contact ?? {};
}

describe("checkout contact copy (#1370)", () => {
  it("en contact subtitle and needPhone are true for phone-only accounts", () => {
    const { subtitle, needPhone } = loadContact("en");
    expect(subtitle).toBe(
      "You'll get order updates in the app, and by email if your account has one.",
    );
    expect(needPhone).toBe(
      "Add your phone number to continue. You'll get order updates in the app, and by email if your account has one.",
    );
  });

  it.each(["en", "fr", "zh"] as const)(
    "%s contact subtitle and needPhone do not promise WhatsApp for order updates",
    (locale) => {
      const { subtitle, needPhone } = loadContact(locale);
      expect(subtitle, "subtitle").toBeTruthy();
      expect(needPhone, "needPhone").toBeTruthy();
      expect(subtitle).not.toMatch(WHATSAPP);
      expect(needPhone).not.toMatch(WHATSAPP);
      expect(subtitle).not.toMatch(UNCONDITIONAL_EMAIL_COPY);
      expect(needPhone).not.toMatch(UNCONDITIONAL_EMAIL_COPY);
    },
  );

  it.each(["bem", "nya"] as const)(
    "%s contact subtitle and needPhone use ⚠ passthrough placeholders",
    (locale) => {
      const { subtitle, needPhone } = loadContact(locale);
      expect(subtitle).toBe(CONTACT_PLACEHOLDER_SUBTITLE);
      expect(needPhone).toMatch(/^⚠ /);
      expect(needPhone).not.toMatch(WHATSAPP);
    },
  );
});
