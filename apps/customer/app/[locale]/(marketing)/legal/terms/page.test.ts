import { readFileSync } from "node:fs";
import { join } from "node:path";

import { loadNamespace } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

const SECTION_IDS = [
  "introduction",
  "marketplace",
  "escrow",
  "pricing",
  "orders",
  "tax",
  "prohibited",
  "liability",
  "changes",
  "contact",
] as const;

describe("/legal/terms page", () => {
  it("declares every anchored section id used in the shell", () => {
    for (const id of SECTION_IDS) {
      expect(PAGE).toContain(`"${id}"`);
    }
  });

  it("uses LegalShell and generateMetadata", () => {
    expect(PAGE).toContain("LegalShell");
    expect(PAGE).toContain("generateMetadata");
    expect(PAGE).toContain("/legal/terms");
  });

  it.each(["en", "bem", "nya"] as const)(
    "resolves terms.title for locale %s without a raw key path",
    async (locale) => {
      const legal = await loadNamespace(locale, "legal");
      const title = legal.terms as { title?: string };
      expect(typeof title.title).toBe("string");
      expect(title.title!.length).toBeGreaterThan(3);
      expect(title.title).not.toMatch(/^terms\./);
    },
  );
});
