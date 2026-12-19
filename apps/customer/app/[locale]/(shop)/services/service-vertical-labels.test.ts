// @vitest-environment node
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const NEW_SERVICE_VERTICALS = [
  "lodging",
  "property",
  "fitness",
  "rentals",
  "family-fun",
  "staffing",
] as const;

const LOCALES = ["en", "bem", "nya", "fr"] as const;

const I18N_ROOT = join(
  dirname(fileURLToPath(import.meta.url)),
  "../../../../../../packages/i18n/messages",
);

function catalogFor(locale: (typeof LOCALES)[number]): Record<string, unknown> {
  return JSON.parse(readFileSync(join(I18N_ROOT, locale, "catalog.json"), "utf8")) as Record<
    string,
    unknown
  >;
}

describe("service browse vertical chip labels", () => {
  it.each(LOCALES)("catalog.services.categories covers archetype verticals (%s)", (locale) => {
    const services = catalogFor(locale).services as { categories?: Record<string, string> };
    expect(services?.categories).toBeDefined();
    for (const slug of NEW_SERVICE_VERTICALS) {
      const label = services.categories?.[slug];
      expect(label, `${locale} missing catalog.services.categories.${slug}`).toBeTruthy();
      expect(label).not.toBe(slug);
    }
  });
});
