import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { resolveOgTagline } from "./og-tagline";

describe("resolveOgTagline", () => {
  it("returns the locale's message, not the English string", () => {
    expect(resolveOgTagline("en")).toContain("Zambia");
    expect(resolveOgTagline("fr")).not.toBe(resolveOgTagline("en"));
    expect(resolveOgTagline("zh")).not.toBe(resolveOgTagline("en"));
  });

  it("never shows the English-placeholder prefix for bem/nya (unreviewed draft text)", () => {
    // bem/nya taglines still carry the ⚠ prefix on disk; the OG image strips it,
    // so until native review lands they render as plain English.
    for (const locale of ["bem", "nya"]) {
      expect(resolveOgTagline(locale)).not.toContain("⚠");
      expect(resolveOgTagline(locale)).toContain("Zambia");
    }
  });

  it("falls back to English for unknown locales", () => {
    expect(resolveOgTagline("xx")).toBe(resolveOgTagline("en"));
    expect(resolveOgTagline(undefined)).toBe(resolveOgTagline("en"));
  });

  it("the OG route no longer hard-codes the English tagline", () => {
    const source = readFileSync(
      join(__dirname, "../../app/[locale]/(shop)/opengraph-image.tsx"),
      "utf8",
    );
    expect(source).not.toContain("escrow-backed");
    expect(source).toContain("resolveOgTagline");
  });
});
