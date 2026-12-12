import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { contrastRatio } from "./brand-theme";
import { chromeClass } from "./chrome";

describe("chromeClass", () => {
  it("maps placements to solid chrome classes", () => {
    expect(chromeClass()).toBe("v-chrome v-chrome--top");
    expect(chromeClass("bottom")).toBe("v-chrome v-chrome--bottom");
    expect(chromeClass("side")).toBe("v-chrome v-chrome--side");
  });

  it("never includes glass classes", () => {
    expect(chromeClass("top")).not.toContain("glass");
  });

  it("re-points --accent so the cart badge (bg-accent text-surface) stays >= 4.5:1", () => {
    const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
    const block = css.slice(css.indexOf(".v-chrome {"), css.indexOf(".v-chrome--top"));
    expect(block).toContain("--accent: #d4d4d8");
    // #d4d4d8 on #000: relative luminance ~0.67 => (0.67+0.05)/0.05 ~ 14:1
    expect(contrastRatio("#d4d4d8", "#000000")).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio("#a1a1aa", "#000000")).toBeGreaterThanOrEqual(4.5);
  });

  it("uses the #1508 dark token values for input border and warning ink on black", () => {
    const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
    const block = css.slice(css.indexOf(".v-chrome {"), css.indexOf(".v-chrome--top"));
    expect(block).toContain("--border-input: #8a8a93");
    expect(block).toContain("--warning-ink: #f2c066");
    expect(contrastRatio("#8a8a93", "#000000")).toBeGreaterThanOrEqual(3);
    expect(contrastRatio("#f2c066", "#000000")).toBeGreaterThanOrEqual(4.5);
  });

  it("css paints solid black with no blur", () => {
    const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
    const block = css.slice(css.indexOf(".v-chrome {"), css.indexOf(".v-chrome--top"));
    expect(block).toContain("--chrome-bg: #000000");
    expect(block).toContain("background: var(--chrome-bg)");
    expect(block).toContain("backdrop-filter: none");
    expect(block).not.toMatch(/blur\(/);
  });
});
