import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { ACCENT_PALETTES, MONO_DARK, MONO_LIGHT } from "@vergeo/ui/src/accent-palette";
import { contrastRatio } from "@vergeo/ui/src/brand-theme";
import { buttonVariantClasses } from "@vergeo/ui/src/button";
import { describe, expect, it } from "vitest";

const COMPONENT = join(dirname(fileURLToPath(import.meta.url)), "report-review.tsx");
const MIN_AA = 4.5;

/** PDP report submit — shared primary token, not fixed white text. */
function readSource(): string {
  return readFileSync(COMPONENT, "utf8");
}

function submitButtonClassChunk(source: string): string {
  const match = source.match(/type="submit"[\s\S]*?className=\{?\[[\s\S]*?\]\.join\(" "\)\}?/);
  expect(match, "submit button className").toBeTruthy();
  return match![0];
}

describe("report-review Submit button (light + dark, 360px + desktop)", () => {
  const source = readSource();

  it("uses the shared primary variant (theme-aware foreground)", () => {
    const chunk = submitButtonClassChunk(source);
    expect(chunk).toContain("buttonVariantClasses.primary");
    expect(chunk).not.toMatch(/\btext-white\b/);
    expect(buttonVariantClasses.primary).toContain("text-[var(--primary-btn-fg)]");
    expect(chunk).not.toMatch(/\b(sm:|md:|lg:|xl:)[\w-]*text-white/);
  });

  it("meets WCAG AA on mono light (default storefront)", () => {
    const ratio = contrastRatio(MONO_LIGHT.primaryBtnFg, MONO_LIGHT.primary);
    expect(ratio).toBeGreaterThanOrEqual(MIN_AA);
  });

  it("meets WCAG AA on mono dark (system dark mode)", () => {
    const ratio = contrastRatio(MONO_DARK.primaryBtnFg, MONO_DARK.primary);
    expect(ratio).toBeGreaterThanOrEqual(MIN_AA);
  });

  it("meets WCAG AA for every accent in light and dark (viewport-independent tokens)", () => {
    for (const palette of Object.values(ACCENT_PALETTES)) {
      expect(
        contrastRatio(palette.light.primaryBtnFg, palette.light.primary),
      ).toBeGreaterThanOrEqual(MIN_AA);
      expect(contrastRatio(palette.dark.primaryBtnFg, palette.dark.primary)).toBeGreaterThanOrEqual(
        MIN_AA,
      );
    }
  });

  it("would fail AA if the old fixed white label were kept in dark mode", () => {
    const broken = contrastRatio("#FFFFFF", MONO_DARK.primary);
    expect(broken).toBeLessThan(MIN_AA);
  });
});
