import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { flattenMessages } from "./catalog";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

/** Developer words that must not reach shoppers or sellers on public pages (#1797). */
const DEVELOPER_WORDS =
  /row-level|RLS\b|private buckets|basis points|points de base|configuration table|table de configuration|平台配置表|行级安全|API access|Accès API|API 接入/i;

function publicTexts(locale: string, file: string, onlyPrefix?: string): Array<[string, string]> {
  const raw = JSON.parse(
    readFileSync(join(messagesRoot, locale, `${file}.json`), "utf8"),
  ) as Parameters<typeof flattenMessages>[0];
  return Object.entries(flattenMessages(raw)).filter(
    ([key]) => onlyPrefix === undefined || key.startsWith(onlyPrefix),
  );
}

describe("plain wording on public legal and seller pitch pages", () => {
  for (const locale of ["en", "fr", "zh"]) {
    it(`${locale}: no developer wording in legal pages or the seller pitch`, () => {
      const texts = [...publicTexts(locale, "legal"), ...publicTexts(locale, "vendor", "pitch.")];
      const offenders = texts
        .filter(([, value]) => DEVELOPER_WORDS.test(value))
        .map(([key]) => key);
      expect(offenders).toEqual([]);
    });
  }
});
