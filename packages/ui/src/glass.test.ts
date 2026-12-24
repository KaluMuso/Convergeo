import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { contrastRatio } from "./brand-theme";
import { glassClass } from "./glass";
import { tokens } from "./tokens";

const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");

describe("overlay surfaces are solid", () => {
  it("the overlay background token is opaque in light and dark", () => {
    const light = /--glass-bg-overlay:\s*var\(--surface-elevated\)/;
    expect(css.match(new RegExp(light.source, "g"))?.length).toBe(2);
    expect(css).not.toMatch(/--glass-bg-overlay:\s*color-mix/);
  });

  it("the scrim behind modals, sheets and the photo viewer is dark", () => {
    expect(css).toMatch(/\.v-glass-scrim \{\s*background-color: color-mix\(in srgb, #000000 72%/);
  });
});

describe("glassClass", () => {
  it("maps variants to classes", () => {
    expect(glassClass()).toBe("v-glass v-glass--overlay");
    expect(glassClass("bar")).toBe("v-glass v-glass--bar");
    expect(glassClass("bar-bottom")).toContain("v-glass--bar-bottom");
    expect(glassClass("card")).toBe("v-glass v-glass--card");
    expect(glassClass("strip")).toBe("v-glass v-glass--strip");
  });
});

describe("glass css contract", () => {
  it("gates blur behind @supports and respects reduced transparency", () => {
    expect(css).toMatch(
      /@supports \(\(-webkit-backdrop-filter: blur\(1px\)\) or \(backdrop-filter: blur\(1px\)\)\)/,
    );
    expect(css).toMatch(/prefers-reduced-transparency: reduce/);
    expect(css).toMatch(/prefers-reduced-motion: reduce/);
    expect(css).toMatch(/--glass-bg:/);
  });
  it("defines dark overrides", () => {
    expect(css).toMatch(/\[data-theme="dark"\] \{\s*--glass-border/);
  });
  it("has an opaque fallback background on .v-glass", () => {
    expect(css).toMatch(/\.v-glass \{\s*background: var\(--glass-bg-fallback\)/);
  });
  it("exposes shared glass-bg and blur bounds", () => {
    expect(css).toMatch(/--glass-bg:/);
    expect(css).toMatch(/--glass-blur-min: 8px/);
    expect(css).toMatch(/--glass-blur-max: 16px/);
  });
});

describe("glass text contrast (WCAG AA on opaque fallback)", () => {
  it("meets 4.5:1 for primary body text in light and dark", () => {
    const lightBg = tokens.colors.surface;
    expect(contrastRatio(tokens.colors.text, lightBg)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(tokens.colors.text2, lightBg)).toBeGreaterThanOrEqual(4.5);

    const dark = tokens.darkColors;
    const darkBg = dark.surfaceElevated;
    expect(contrastRatio(dark.text, darkBg)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(dark.text2, darkBg)).toBeGreaterThanOrEqual(4.5);
  });

  it("meets 4.5:1 for hero panel copy on the malachite panel ground", () => {
    expect(contrastRatio(tokens.colors.panelText, tokens.colors.panel)).toBeGreaterThanOrEqual(4.5);
  });
});
