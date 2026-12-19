import { readFileSync } from "node:fs";
import { join } from "node:path";

import { loadNamespace } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

describe("/privacy alias (LB-L08)", () => {
  it("permanently redirects to canonical /legal/privacy", () => {
    expect(PAGE).toContain("permanentRedirect");
    expect(PAGE).toContain("/legal/privacy");
    expect(PAGE).not.toContain("notFound");
  });

  it.each(["en", "bem", "nya"] as const)(
    "privacy policy title resolves for %s via legal namespace",
    async (locale) => {
      const legal = await loadNamespace(locale, "legal");
      const privacy = legal.privacy as { title?: string };
      expect(typeof privacy.title).toBe("string");
      expect(privacy.title!.length).toBeGreaterThan(3);
    },
  );
});
