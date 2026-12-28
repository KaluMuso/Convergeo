import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const MESSAGES = join(fileURLToPath(new URL(".", import.meta.url)), "..", "messages");

/** Cash words per language. Cash orders are off, so the Returns page must not promise them. */
const CASH_WORDS: Record<string, RegExp> = {
  en: /\bcash\b/i,
  fr: /espèces/i,
  zh: /现金/,
  bem: /\bcash\b/i,
  nya: /\bcash\b/i,
};

describe("Returns page change-of-mind refund text", () => {
  for (const [locale, cash] of Object.entries(CASH_WORDS)) {
    it(`${locale} talks about Mobile Money refunds only, not cash orders`, () => {
      const legal = JSON.parse(readFileSync(join(MESSAGES, locale, "legal.json"), "utf8"));
      const body: string = legal.returns.sections.lane2Refund.body;
      expect(body).toContain("Mobile Money");
      expect(body).not.toMatch(cash);
    });
  }
});
