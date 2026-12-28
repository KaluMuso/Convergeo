import { readFileSync } from "node:fs";
import { join } from "node:path";

import { createTranslator } from "next-intl";
import { describe, expect, it } from "vitest";

import auth from "../../../../../../packages/i18n/messages/en/auth.json";

describe("create account terms line", () => {
  it("keeps the {terms} and {privacy} placeholders when read raw", () => {
    const t = createTranslator({ locale: "en", messages: { auth }, namespace: "auth" });
    const raw = String(t.raw("signup.termsNotice"));
    expect(raw).toContain("{terms}");
    expect(raw).toContain("{privacy}");
  });

  it("the signup page reads the line raw, never formatted without values", () => {
    const source = readFileSync(join(__dirname, "page.tsx"), "utf8");
    expect(source).toContain('t.raw("signup.termsNotice")');
    expect(source).not.toContain('t("signup.termsNotice")');
  });
});
