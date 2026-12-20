import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { SERVICE_VERTICALS } from "./_components/service-verticals";

const ARCHETYPE_CHIPS = ["lodging", "property", "fitness", "rentals", "family-fun", "staffing"];

const LOCALES = ["en", "fr", "zh", "bem", "nya"] as const;

function categories(locale: string): Record<string, string> {
  const raw = JSON.parse(
    readFileSync(
      join(__dirname, "../../../../../../packages/i18n/messages", locale, "services.json"),
      "utf8",
    ),
  ) as { categories: Record<string, string> };
  return raw.categories;
}

describe("service category chips", () => {
  it("accepts the archetype verticals in the browse filter", () => {
    for (const slug of ARCHETYPE_CHIPS) {
      expect(SERVICE_VERTICALS).toContain(slug);
    }
  });

  it("has a real label for lodging, property, fitness, rentals, family fun, and staffing", () => {
    for (const locale of LOCALES) {
      const labels = categories(locale);
      for (const slug of ARCHETYPE_CHIPS) {
        const label = labels[slug];
        expect(label, `${locale} ${slug}`).toEqual(expect.any(String));
        if (typeof label !== "string") {
          return;
        }
        expect(label, `${locale} ${slug}`).not.toBe(slug);
        expect(label.length, `${locale} ${slug}`).toBeGreaterThan(0);
      }
    }
  });
});
