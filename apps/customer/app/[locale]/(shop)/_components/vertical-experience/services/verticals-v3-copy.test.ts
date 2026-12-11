import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const repoRoot = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../../../../../../../..",
);

function readVerticals(locale: string): {
  services?: Record<string, string>;
  v3?: Record<string, string>;
} {
  const file = path.join(repoRoot, "packages/i18n/messages", locale, "verticals.json");
  return JSON.parse(readFileSync(file, "utf8")) as {
    services?: Record<string, string>;
    v3?: Record<string, string>;
  };
}

const LOCALES = ["en", "bem", "nya", "fr", "zh"] as const;

describe("verticals services and v3 copy", () => {
  const english = readVerticals("en");

  it("keeps services and v3 keys in every locale", () => {
    expect(english.services).toBeTruthy();
    expect(english.v3).toBeTruthy();
    for (const locale of LOCALES) {
      const messages = readVerticals(locale);
      expect(Object.keys(messages.services ?? {}).sort(), locale).toEqual(
        Object.keys(english.services ?? {}).sort(),
      );
      expect(Object.keys(messages.v3 ?? {}).sort(), locale).toEqual(
        Object.keys(english.v3 ?? {}).sort(),
      );
    }
  });

  it("uses Convergeo and Mobile Money, and warning placeholders in bem and nya", () => {
    const blob = JSON.stringify({ services: english.services, v3: english.v3 });
    expect(blob).toContain("Convergeo");
    expect(blob).toContain("Mobile Money");
    expect(blob).not.toMatch(/MoMo/);
    expect(blob).not.toMatch(/Vergeo5/);

    for (const locale of ["bem", "nya"] as const) {
      const messages = readVerticals(locale);
      for (const [key, value] of Object.entries(messages.services ?? {})) {
        if (key === "includeMarker") {
          continue;
        }
        expect(value.startsWith(":warning:"), `${locale}.services.${key}`).toBe(true);
      }
      for (const [key, value] of Object.entries(messages.v3 ?? {})) {
        expect(value.startsWith(":warning:"), `${locale}.v3.${key}`).toBe(true);
      }
    }
  });
});
