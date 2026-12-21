import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

const EN_HELP = "We will send a code to your phone. No code?";

const REDUNDANT_EMAIL_IN_HELP =
  /Utilisez l'e-mail|改用电子邮件|bomfyeni email|gwiritsani ntchito email/i;

function loadAuth(locale: string) {
  return JSON.parse(readFileSync(join(messagesRoot, locale, "auth.json"), "utf8")) as {
    login: { phoneHelp: string; emailToggle: string };
    signup: { phoneHelp: string; emailToggle: string };
  };
}

describe("auth phoneHelp (#1344)", () => {
  it("keeps English help short — email is a separate control", () => {
    const auth = loadAuth("en");
    expect(auth.login.phoneHelp).toBe(EN_HELP);
    expect(auth.signup.phoneHelp).toBe(EN_HELP);
    expect(auth.login.phoneHelp).not.toMatch(REDUNDANT_EMAIL_IN_HELP);
  });

  it.each(["fr", "zh"] as const)("drops the duplicate email sentence in %s", (locale) => {
    const auth = loadAuth(locale);
    expect(auth.login.phoneHelp).not.toMatch(REDUNDANT_EMAIL_IN_HELP);
    expect(auth.signup.phoneHelp).not.toMatch(REDUNDANT_EMAIL_IN_HELP);
    expect(auth.login.emailToggle).toMatch(/email|e-mail|电子邮件/i);
  });

  it.each(["bem", "nya"] as const)(
    "uses ⚠ English placeholders for %s until vernacular review",
    (locale) => {
      const auth = loadAuth(locale);
      expect(auth.login.phoneHelp).toBe(`⚠ ${EN_HELP}`);
      expect(auth.signup.phoneHelp).toBe(`⚠ ${EN_HELP}`);
    },
  );
});
