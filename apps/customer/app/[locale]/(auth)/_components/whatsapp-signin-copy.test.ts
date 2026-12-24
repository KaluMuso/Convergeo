import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const auth = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../../../packages/i18n/messages/en/auth.json"), "utf8"),
) as Record<string, Record<string, string>>;

describe("WhatsApp sign-in wording (English)", () => {
  const keys: Array<[string, string]> = [
    ["login", "phoneLabel"],
    ["login", "phoneHelp"],
    ["login", "submit"],
    ["login", "phoneToggle"],
    ["signup", "phoneLabel"],
    ["signup", "phoneHelp"],
    ["signup", "submit"],
    ["signup", "phoneToggle"],
    ["otp", "sent"],
    ["otp", "sentIfAccount"],
  ];

  it.each(keys)("%s.%s names WhatsApp and never SMS or phone sign-in", (section, key) => {
    const text = auth[section]?.[key] ?? "";
    expect(text).toMatch(/whatsapp/i);
    expect(text).not.toMatch(/sms|text message|phone sign-in|coming soon/i);
  });

  it("offers the toggle as Continue with WhatsApp", () => {
    expect(auth.login?.phoneToggle).toBe("Continue with WhatsApp");
    expect(auth.signup?.phoneToggle).toBe("Continue with WhatsApp");
  });
});
