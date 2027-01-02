import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { FOCUS_RING_LIGHT, tokens } from "./tokens";

function lum(hex: string): number {
  const n = hex.replace("#", "");
  const c = [0, 2, 4].map((i) => {
    const s = Number.parseInt(n.slice(i, i + 2), 16) / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!;
}
function ratio(a: string, b: string): number {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}
function mix(fg: string, bg: string, a: number): string {
  const f = (h: string, i: number) => Number.parseInt(h.replace("#", "").slice(i, i + 2), 16);
  return (
    "#" +
    [0, 2, 4]
      .map((i) =>
        Math.round(f(fg, i) * a + f(bg, i) * (1 - a))
          .toString(16)
          .padStart(2, "0"),
      )
      .join("")
  );
}

const LIGHT_GROUNDS = ["#FFFFFF", "#FAFAFA", "#F7F6F2", "#F4F4F5"];
const DARK_GROUNDS = ["#0A0A0B", "#111113", "#18181B", "#27272A"];

/** Every `--focus-ring` declaration in base.css and the seasonal presets. */
function ringDeclarations(): Array<{ value: string; src: string }> {
  const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
  const presets = readFileSync(join(__dirname, "theme-presets.ts"), "utf8");
  const out: Array<{ value: string; src: string }> = [];
  for (const [src, text] of [
    ["base.css", css],
    ["theme-presets.ts", presets],
  ] as const) {
    for (const m of text.matchAll(/--focus-ring"?[:,]\s*"?([^;"\]]+)/g)) {
      // `inherit` (the .v-chrome--lg-off reset) takes the parent's already-checked ring.
      if (m[1]!.trim() === "inherit") continue;
      out.push({ value: m[1]!.trim(), src });
    }
  }
  return out;
}

describe("a11y contrast (WCAG 1.4.11 / 1.4.3)", () => {
  it("token focus ring is opaque and >=3:1 on every light ground", () => {
    expect(tokens.boxShadow.focusRing).not.toMatch(/rgba|transparent/);
    for (const g of LIGHT_GROUNDS) {
      expect(ratio(FOCUS_RING_LIGHT, g)).toBeGreaterThanOrEqual(3);
    }
  });

  it("every --focus-ring (base.css accents/dark, presets) is opaque and >=3:1 on its grounds", () => {
    const decls = ringDeclarations();
    expect(decls.length).toBeGreaterThanOrEqual(10);
    for (const { value, src } of decls) {
      expect(value, `${src}: ${value}`).not.toMatch(/rgba|[0-9]\.[0-9]/);
      const outer = value.match(/0 0 0 4px (#[0-9a-fA-F]{6})/);
      expect(outer, `${src}: ${value}`).not.toBeNull();
      // Inner gap var tells us the mode: --surface = light, --bg = dark.
      const grounds = value.includes("var(--bg)") ? DARK_GROUNDS : LIGHT_GROUNDS;
      for (const g of grounds) {
        // gold-light preset is the tightest case (3.05); the floor is 3.
        expect(ratio(outer![1]!, g), `${src}: ${value} on ${g}`).toBeGreaterThanOrEqual(3);
      }
    }
  });

  it("hero subtitle uses full panel-text on a bright slide with its text scrim (AA 4.5:1)", () => {
    const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
    const subtitle = css.match(/\.v-hero__subtitle \{([\s\S]*?)\n\}/)?.[1] ?? "";
    expect(subtitle).toContain("color: var(--panel-text)");
    expect(subtitle).not.toMatch(/panel-text\) 82%/);
    const panel = "#18181b";
    const panelText = "#fafafa";
    const scrimMatch = subtitle.match(/var\(--panel\) (\d+)%/);
    expect(scrimMatch).not.toBeNull();
    const scrimAlpha = Number(scrimMatch![1]) / 100;
    const slideGround = "#ffffff";
    const subtitleGround = mix(panel, slideGround, scrimAlpha);
    expect(ratio(panelText, subtitleGround)).toBeGreaterThanOrEqual(4.5);
  });

  it("solid chrome re-points --price, --discount and --success so they read on black (AA 4.5:1)", () => {
    const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
    const block = css.match(/\n\.v-chrome \{([\s\S]*?)\n\}/)?.[1] ?? "";
    expect(block).not.toBe("");
    const chromeBg = block.match(/--chrome-bg:\s*(#[0-9a-fA-F]{6})/)?.[1];
    const chromeInk = block.match(/--chrome-ink:\s*(#[0-9a-fA-F]{6})/)?.[1];
    expect(chromeBg).toBeDefined();
    expect(chromeInk).toBeDefined();
    // Without this, light-theme price ink (#18181b) renders on black at about 1.2:1.
    expect(block).toMatch(/--price:\s*var\(--chrome-ink\)/);
    expect(ratio(chromeInk!, chromeBg!)).toBeGreaterThanOrEqual(4.5);
    const discount = block.match(/--discount:\s*(#[0-9a-fA-F]{6})/)?.[1];
    expect(discount).toBeDefined();
    expect(ratio(discount!, chromeBg!)).toBeGreaterThanOrEqual(4.5);
    const success = block.match(/--success:\s*(#[0-9a-fA-F]{6})/)?.[1];
    expect(success).toBeDefined();
    expect(ratio(success!, chromeBg!)).toBeGreaterThanOrEqual(4.5);
  });

  it("border-input is >=3:1 on all grounds incl. surface-elevated", () => {
    for (const g of [...LIGHT_GROUNDS]) {
      expect(ratio(tokens.colors.borderInput, g)).toBeGreaterThanOrEqual(3);
    }
    for (const g of DARK_GROUNDS) {
      expect(ratio(tokens.darkColors.borderInput, g)).toBeGreaterThanOrEqual(3);
    }
  });

  it("warning-ink is >=4.5:1 on its real 10% warning tint over every ground", () => {
    for (const g of LIGHT_GROUNDS) {
      expect(
        ratio(tokens.colors.warningInk, mix(tokens.colors.warning, g, 0.1)),
      ).toBeGreaterThanOrEqual(4.5);
    }
    for (const g of DARK_GROUNDS) {
      expect(
        ratio(tokens.darkColors.warningInk, mix(tokens.colors.warning, g, 0.1)),
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
});
