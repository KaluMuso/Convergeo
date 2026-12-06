import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { glassClass } from "./glass";

const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");

describe("glassClass", () => {
  it("maps variants to classes", () => {
    expect(glassClass()).toBe("v-glass v-glass--overlay");
    expect(glassClass("bar")).toBe("v-glass v-glass--bar");
    expect(glassClass("bar-bottom")).toContain("v-glass--bar-bottom");
    expect(glassClass("card")).toBe("v-glass v-glass--card");
  });
});

function contrastRatio(foreground: string, background: string): number {
  const parse = (hex: string) => {
    const n = hex.replace("#", "");
    return [
      Number.parseInt(n.slice(0, 2), 16),
      Number.parseInt(n.slice(2, 4), 16),
      Number.parseInt(n.slice(4, 6), 16),
    ] as [number, number, number];
  };
  const lum = ([r, g, b]: [number, number, number]) => {
    const ch = (c: number) => {
      const s = c / 255;
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
  };
  const fg = lum(parse(foreground));
  const bg = lum(parse(background));
  const lighter = Math.max(fg, bg);
  const darker = Math.min(fg, bg);
  return (lighter + 0.05) / (darker + 0.05);
}

/** Opaque glass fallback surfaces (--surface-elevated under reduced transparency). */
const glassTextPairs = [
  { name: "light text on glass fallback", foreground: "#18181b", background: "#ffffff" },
  { name: "light text-2 on glass fallback", foreground: "#52525b", background: "#ffffff" },
  { name: "dark text on glass fallback", foreground: "#fafafa", background: "#27272a" },
  { name: "dark text-2 on glass fallback", foreground: "#a1a1aa", background: "#27272a" },
];

describe("glass css contract", () => {
  it("gates blur behind @supports and respects reduced transparency", () => {
    expect(css).toMatch(
      /@supports \(\(-webkit-backdrop-filter: blur\(1px\)\) or \(backdrop-filter: blur\(1px\)\)\)/,
    );
    expect(css).toMatch(/prefers-reduced-transparency: reduce/);
    expect(css).toMatch(/prefers-reduced-motion: reduce/);
  });
  it("keeps --glass-blur in the 8–16px range", () => {
    const match = css.match(/--glass-blur:\s*([\d.]+)px/);
    expect(match).not.toBeNull();
    const px = Number(match![1]);
    expect(px).toBeGreaterThanOrEqual(8);
    expect(px).toBeLessThanOrEqual(16);
  });
  it("documents WCAG AA text on opaque glass fallbacks (light and dark)", () => {
    for (const pair of glassTextPairs) {
      const ratio = contrastRatio(pair.foreground, pair.background);
      expect(ratio, `${pair.name}: ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
  });
  it("defines dark overrides", () => {
    expect(css).toMatch(/\[data-theme="dark"\] \{\s*--glass-border/);
  });
  it("has an opaque fallback background on .v-glass", () => {
    expect(css).toMatch(/\.v-glass \{\s*background: var\(--glass-bg-fallback\)/);
  });
});
