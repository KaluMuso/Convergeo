import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const globalsCss = readFileSync(resolve(import.meta.dirname, "globals.css"), "utf8");
const themeCss = readFileSync(
  resolve(import.meta.dirname, "../../../packages/ui/src/styles/theme.css"),
  "utf8",
);

describe("customer globals motion (C-U11)", () => {
  it("skips shop entrance until motion-ready and caps at --dur", () => {
    expect(globalsCss).toContain(".shop-main {\n  animation: none;");
    expect(globalsCss).toContain("html.motion-ready .shop-main");
    expect(globalsCss).toContain("animation: page-in var(--dur)");
  });

  it("uses transform-based skeleton shimmer with reduced-motion off", () => {
    expect(globalsCss).toContain("@keyframes v-shimmer-slide");
    expect(globalsCss).toContain('[data-testid="skeleton"]::after');
    expect(globalsCss).toContain("prefers-reduced-motion: reduce");
    expect(globalsCss).toMatch(/v-shimmer-slide[\s\S]*translateX/);
  });

  // A filled transform, even translateY(0), stays on the element after the
  // animation and pins `position: fixed` children (bottom bars, lightbox) to it
  // instead of the screen.
  it("never holds the entrance transform after it finishes", () => {
    const rules = `${globalsCss}\n${themeCss}`.match(/[^{}]+\{[^{}]*\}/g) ?? [];
    const entrance = rules.filter((rule) => /animation(-name)?:\s*page-in\b/.test(rule));

    expect(entrance.length).toBeGreaterThanOrEqual(6);
    for (const rule of entrance) {
      expect(rule).toMatch(/\bbackwards\b/);
      expect(rule).not.toMatch(/\b(both|forwards)\b/);
    }
  });
});
