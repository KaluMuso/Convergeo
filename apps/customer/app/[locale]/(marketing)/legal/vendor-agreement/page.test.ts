import { readFileSync } from "node:fs";
import { join } from "node:path";

import { loadNamespace } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

const SECTION_IDS = [
  "introduction",
  "commissions",
  "payouts",
  "listing",
  "returns",
  "prohibited",
  "kyc",
  "termination",
  "changes",
  "contact",
] as const;

describe("/legal/vendor-agreement page", () => {
  it("declares anchored sections and an accessible commission table", () => {
    for (const id of SECTION_IDS) {
      expect(PAGE).toContain(`"${id}"`);
    }
    expect(PAGE).toContain('aria-labelledby="commission-table-heading"');
    expect(PAGE).toContain("scope=");
  });

  it.each(["en", "bem", "nya"] as const)(
    "resolves vendorAgreement.title for locale %s",
    async (locale) => {
      const legal = await loadNamespace(locale, "legal");
      const block = legal.vendorAgreement as { title?: string };
      expect(typeof block.title).toBe("string");
      expect(block.title!.length).toBeGreaterThan(3);
    },
  );
});
