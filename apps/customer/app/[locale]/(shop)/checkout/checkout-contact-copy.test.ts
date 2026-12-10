import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const MESSAGES_ROOT = join(import.meta.dirname, "../../../../../../packages/i18n/messages");

const WHATSAPP = /whatsapp/i;

const CONTACT_PLACEHOLDER_SUBTITLE = "⚠ We send order updates by email and in the app.";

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
  it.each(["en", "fr", "zh"] as const)(
    "%s contact subtitle and needPhone do not promise WhatsApp for order updates",
    (locale) => {
      const { subtitle, needPhone } = loadContact(locale);
      expect(subtitle, "subtitle").toBeTruthy();
      expect(needPhone, "needPhone").toBeTruthy();
      expect(subtitle).not.toMatch(WHATSAPP);
      expect(needPhone).not.toMatch(WHATSAPP);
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
