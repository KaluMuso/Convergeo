import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { contrastRatio } from "./brand-theme";
import { chromeClass } from "./chrome";

const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");

describe("chromeClass", () => {
  it("maps variants to solid chrome classes", () => {
    expect(chromeClass()).toBe("v-chrome v-chrome--bar");
    expect(chromeClass("bar-bottom")).toContain("v-chrome--bar-bottom");
    expect(chromeClass("sidebar")).toBe("v-chrome v-chrome--sidebar");
  });
});

describe("chrome css contract", () => {
  it("uses opaque backgrounds and explicitly disables backdrop-filter", () => {
    expect(css).toMatch(/\.v-chrome \{\s*background: var\(--chrome-bg\)/);
    expect(css).toMatch(/\.v-chrome \{[^}]*backdrop-filter: none/);
    expect(css).not.toMatch(/\.v-chrome[^}]*backdrop-filter: blur/);
  });

  it("declares chrome semantic custom properties", () => {
    expect(css).toMatch(/--chrome-bg:/);
    expect(css).toMatch(/--chrome-fg:/);
    expect(css).toMatch(/--chrome-cta:/);
  });
});

describe("chrome text contrast (WCAG AA on black chrome)", () => {
  it("meets 4.5:1 for foreground and muted copy on #000000", () => {
    const bg = "#000000";
    const fg = "#FAFAFA";
    const muted = "#A1A1AA";
    expect(contrastRatio(fg, bg)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(muted, bg)).toBeGreaterThanOrEqual(4.5);
  });
});
