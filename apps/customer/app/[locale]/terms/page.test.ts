import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

describe("/terms alias (LB-L08)", () => {
  it("permanently redirects to canonical /legal/terms", () => {
    expect(PAGE).toContain("permanentRedirect");
    expect(PAGE).toContain("/legal/terms");
    expect(PAGE).toContain("robots: { index: false");
  });

  it("builds locale-aware redirect paths", () => {
    expect(PAGE).toContain("`/${locale}/legal/terms`");
    expect(PAGE).toContain('permanentRedirect("/en/legal/terms")');
  });
});
