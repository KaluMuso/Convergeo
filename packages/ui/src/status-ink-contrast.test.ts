import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

/** Status text (error / success / warning) must reach WCAG AA 4.5:1 on every surface it sits on. */
const css = readFileSync(join(__dirname, "styles/base.css"), "utf8");
const theme = readFileSync(join(__dirname, "styles/theme.css"), "utf8");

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
  const f = (h: string, i: number) => Number.parseInt(h.slice(1 + i, 3 + i), 16);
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

type Block = { selector: string; decls: Map<string, string> };
const blocks: Block[] = [];
for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  const decls = new Map<string, string>();
  for (const d of m[2]!.matchAll(/(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;/g)) {
    decls.set(d[1]!, d[2]!.toLowerCase());
  }
  blocks.push({ selector: m[1]!.replace(/\/\*[\s\S]*?\*\//g, "").trim(), decls });
}
const find = (sel: RegExp, name: string) =>
  blocks.filter((b) => sel.test(b.selector) && b.decls.has(name)).map((b) => b.decls.get(name)!);

const DARK = /data-theme="dark"/;
const LIGHT_ROOT = /^:root\b|^\[data-accent="(green|blue|gold)"\]$/m;
const CHROME = /^\.v-chrome$/;

function grounds(sel: RegExp): string[] {
  return ["--bg", "--bg-2", "--surface", "--surface-elevated"].flatMap((n) => find(sel, n));
}
// Page grounds per theme, plus the solid chrome (header, bottom bar, sidebars) which is dark in both.
const LIGHT_GROUNDS = [...new Set(grounds(LIGHT_ROOT))];
const DARK_GROUNDS = [...new Set(grounds(DARK))];
const CHROME_GROUNDS = ["#000000", "#18181b", "#09090b"];

const ink = (sel: RegExp, name: string) => find(sel, name).at(-1)!;
const FILL = {
  success: "#1e7a4c",
  danger: "#b3261e",
  warning: "#b7791f",
  info: "#1d5e8c",
} as const;

describe("status text contrast (WCAG 1.4.3, 4.5:1)", () => {
  it("found the grounds it checks", () => {
    expect(LIGHT_GROUNDS.length).toBeGreaterThanOrEqual(4);
    expect(DARK_GROUNDS.length).toBeGreaterThanOrEqual(6);
  });

  const cases: Array<[string, RegExp, string[]]> = [
    ["light", /^:root\b/m, LIGHT_GROUNDS],
    ["dark", DARK, DARK_GROUNDS],
    ["chrome", CHROME, CHROME_GROUNDS],
  ];
  for (const [mode, sel, gs] of cases) {
    for (const kind of ["success", "danger", "warning", "info"] as const) {
      it(`${kind} text reaches 4.5:1 on every ${mode} surface and its own tints`, () => {
        const inkName =
          kind === "warning" ? "warning-ink" : kind === "info" ? "info-ink" : `${kind}-ink`;
        const value = ink(sel, `--${inkName}`);
        expect(value, `${mode} --${kind}-ink`).toMatch(/^#[0-9a-f]{6}$/);
        for (const g of gs) {
          for (const bg of [g, mix(FILL[kind], g, 0.1), mix(FILL[kind], g, 0.15)]) {
            expect(ratio(value, bg), `${mode} ${kind} ${value} on ${bg}`).toBeGreaterThanOrEqual(
              4.5,
            );
          }
        }
      });
    }
  }

  it("text-danger / text-success / text-warning read the ink tokens; fills keep the fill tokens", () => {
    expect(theme).toMatch(/--text-color-danger:\s*var\(--danger-ink\)/);
    expect(theme).toMatch(/--text-color-success:\s*var\(--success-ink\)/);
    expect(theme).toMatch(/--text-color-warning:\s*var\(--warning-ink\)/);
    expect(theme).toMatch(/--text-color-info:\s*var\(--info-ink\)/);
    expect(theme).toMatch(/--color-danger:\s*var\(--danger\)/);
    expect(theme).toMatch(/--color-success:\s*var\(--success\)/);
    expect(theme).toMatch(/--color-warning:\s*var\(--warning\)/);
    expect(theme).toMatch(/--color-info:\s*var\(--info\)/);
  });

  it("the lg-off reset hands the ink tokens back to the page theme", () => {
    const reset = css.match(/\.v-chrome--lg-off\s*\{([^}]*)\}/)![1]!;
    expect(reset).toContain("--success-ink: inherit");
    expect(reset).toContain("--danger-ink: inherit");
    expect(reset).toContain("--info-ink: inherit");
  });
});
