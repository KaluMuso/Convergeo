import { describe, expect, it } from "vitest";

import { buildTailwindTheme } from "../tailwind-preset";
import {
  a11yUiContrastPairs,
  contrastPairs,
  tagTint,
  tokens,
  warningChipContrastPairs,
} from "./tokens";

function parseHex(hex: string): [number, number, number] {
  const normalized = hex.replace("#", "");
  const r = Number.parseInt(normalized.slice(0, 2), 16);
  const g = Number.parseInt(normalized.slice(2, 4), 16);
  const b = Number.parseInt(normalized.slice(4, 6), 16);
  return [r, g, b];
}

function parseColor(color: string): [number, number, number] {
  if (color.startsWith("#")) {
    return parseHex(color);
  }
  const rgbaMatch = color.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
  if (rgbaMatch) {
    return [Number(rgbaMatch[1]), Number(rgbaMatch[2]), Number(rgbaMatch[3])];
  }
  throw new Error(`Unsupported color format: ${color}`);
}

function relativeLuminance([r, g, b]: [number, number, number]): number {
  const channel = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function contrastRatio(foreground: string, background: string): number {
  const fg = relativeLuminance(parseColor(foreground));
  const bg = relativeLuminance(parseColor(background));
  const lighter = Math.max(fg, bg);
  const darker = Math.min(fg, bg);
  return (lighter + 0.05) / (darker + 0.05);
}

describe("tokens", () => {
  it("defaults to the mono v2 identity", () => {
    expect(tokens.colors).toMatchObject({
      bg: "#FAFAFA",
      panel: "#18181B",
      text: "#18181B",
      primary: "#18181B",
      primaryDeep: "#09090B",
      primaryTint: "#F4F4F5",
      accent: "#3F3F46",
    });
    expect(tokens.fonts.display).toContain("Bricolage Grotesque");
    expect(tokens.fontSize.hero).toBe("clamp(2.125rem, 1.4rem + 3.2vw, 3.75rem)");
    expect(tokens.fontSize.h2).toBe("clamp(1.375rem, 1.15rem + 1vw, 1.875rem)");
    expect(tokens.transitionDuration.page).toBe("320ms");
  });

  it("tagTint applies alpha suffix recipe", () => {
    expect(tagTint("#C8861A")).toEqual({
      bg: "#C8861A1A",
      border: "#C8861A33",
      text: "#C8861A",
    });
  });

  it("contrast pairs meet WCAG AA (≥4.5:1) for normal text", () => {
    for (const pair of contrastPairs) {
      const ratio = contrastRatio(pair.foreground, pair.background);
      expect(ratio, `${pair.name}: ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("a11y UI pairs meet WCAG 3:1 on surfaces (light and dark)", () => {
    for (const pair of a11yUiContrastPairs) {
      const ratio = contrastRatio(pair.foreground, pair.background);
      expect(ratio, `${pair.name}: ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(pair.min);
    }
  });

  it("warning chip ink meets WCAG AA on warning/10 tint (light and dark)", () => {
    for (const pair of warningChipContrastPairs) {
      const ratio = contrastRatio(pair.foreground, pair.background);
      expect(ratio, `${pair.name}: ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe("tailwind preset theme", () => {
  const theme = buildTailwindTheme();

  it("matches snapshot of resolved theme keys", () => {
    expect(theme).toMatchSnapshot();
  });

  it("exports all required theme namespaces", () => {
    expect(theme.colors).toBeDefined();
    expect(theme.fontFamily).toBeDefined();
    expect(theme.fontSize).toBeDefined();
    expect(theme.spacing).toBeDefined();
    expect(theme.borderRadius).toBeDefined();
    expect(theme.boxShadow).toBeDefined();
    expect(theme.transitionDuration).toBeDefined();
    expect(theme.transitionTimingFunction).toBeDefined();
  });

  it("maps token colors into theme without default Tailwind palette", () => {
    const colors = theme.colors as Record<string, unknown>;
    expect(colors.bg).toBe(tokens.colors.bg);
    expect(colors.primary).toMatchObject({ DEFAULT: tokens.colors.primary });
    expect(colors.warning).toMatchObject({
      DEFAULT: tokens.colors.warning,
      ink: tokens.colors.warningInk,
    });
    expect(colors.cat).toMatchObject({ beauty: tokens.colors.catBeauty });
    expect(colors.red).toBeUndefined();
    expect(colors.blue).toBeUndefined();
    expect(colors.slate).toBeUndefined();
  });
});
