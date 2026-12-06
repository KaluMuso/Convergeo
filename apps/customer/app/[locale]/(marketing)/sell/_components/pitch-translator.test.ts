import { DEFAULT_LOCALE, loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { describe, expect, it } from "vitest";

import enVendor from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { FAQ_KEYS } from "./faq";
import {
  resolvePitchTranslation,
  UNTRANSLATED_PITCH_PREFIX,
  wrapPitchTranslator,
  type PitchTranslator,
} from "./pitch-translator";

function buildPitchTranslator(
  locale: Locale,
  vendorMessages: AbstractIntlMessages,
): PitchTranslator {
  return createTranslator({
    locale,
    messages: { vendor: vendorMessages },
    namespace: "vendor.pitch",
  }) as unknown as PitchTranslator;
}

function collectPitchLeafKeys(node: Record<string, unknown>, prefix = ""): string[] {
  const keys: string[] = [];
  for (const [key, value] of Object.entries(node)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") {
      keys.push(path);
    } else if (value && typeof value === "object") {
      keys.push(...collectPitchLeafKeys(value as Record<string, unknown>, path));
    }
  }
  return keys;
}

const PITCH_KEYS = collectPitchLeafKeys(enVendor.pitch as Record<string, unknown>);

const SELL_RENDER_KEYS = [
  ...PITCH_KEYS,
  ...FAQ_KEYS.flatMap((key) => [`faq.items.${key}.question`, `faq.items.${key}.answer`]),
];

describe("pitch-translator", () => {
  it("detects the bem/nya untranslated-prefix marker", () => {
    expect(UNTRANSLATED_PITCH_PREFIX.test("⚠ Sell on Vergeo5")).toBe(true);
    expect(UNTRANSLATED_PITCH_PREFIX.test("⚠Sell on Vergeo5")).toBe(true);
    expect(UNTRANSLATED_PITCH_PREFIX.test("Sell on Vergeo5")).toBe(false);
  });

  it("falls back to English when localized copy carries the marker", () => {
    const tEn = (key: string) => `en:${key}`;
    const tBem = (key: string) => `⚠ en:${key}`;

    expect(resolvePitchTranslation(tBem, tEn, "meta.title")).toBe("en:meta.title");
    expect(resolvePitchTranslation(tBem, tEn, "hero.headline", { rate: 5 })).toBe(
      "en:hero.headline",
    );
  });

  it("keeps real bem/nya translations when the marker is absent", () => {
    const tEn = () => "English headline";
    const tBem = () => "Ukulandika kwabula ukulipila.";

    expect(resolvePitchTranslation(tBem, tEn, "hero.headline")).toBe(
      "Ukulandika kwabula ukulipila.",
    );
  });
});

describe("sell page pitch output", () => {
  for (const locale of ["bem", "nya"] as const) {
    it(`renders ${locale} without a leading untranslated marker on vendor.pitch keys`, async () => {
      const localizedVendor = await loadNamespace(locale, "vendor");
      const englishVendor = await loadNamespace(DEFAULT_LOCALE, "vendor");
      const t = wrapPitchTranslator(
        locale,
        buildPitchTranslator(locale, localizedVendor),
        buildPitchTranslator(DEFAULT_LOCALE, englishVendor),
      );

      for (const key of SELL_RENDER_KEYS) {
        const value = t(key);
        expect(value, key).not.toMatch(/^\s*⚠/);
        expect(value, key).not.toMatch(/^\s*:warning:/i);
      }
    });
  }
});
