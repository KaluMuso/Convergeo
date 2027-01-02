import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const globalsCss = readFileSync(resolve(import.meta.dirname, "globals.css"), "utf8");

/** Strip comments so the assertions only see real declarations. */
const css = globalsCss.replace(/\/\*[\s\S]*?\*\//g, "");

describe("sticky bars (#1934)", () => {
  it("clips sideways overflow on html/body instead of hiding it", () => {
    const rule = /(?:^|\n)html,\s*body\s*\{([^}]*)\}/.exec(css);
    expect(rule).not.toBeNull();
    expect(rule?.[1]).toContain("overflow-x: clip");
    expect(rule?.[1]).toContain("max-width: 100vw");
  });

  it("never sets overflow-x: hidden on body (it would break position: sticky)", () => {
    expect(css).not.toMatch(/(?:^|\n)\s*body\s*\{[^}]*overflow-x:\s*hidden/);
    expect(css).not.toMatch(/(?:^|\n)html,\s*body\s*\{[^}]*overflow-x:\s*hidden/);
  });
});

describe("cart total bar", () => {
  it("marks itself and keeps focused controls clear of it on phones", () => {
    const groups = readFileSync(
      resolve(import.meta.dirname, "[locale]/(shop)/_components/cart/vendor-groups.tsx"),
      "utf8",
    );
    expect(groups).toContain("data-cart-sticky");
    expect(css).toMatch(/html:has\(\[data-cart-sticky\]\)\s*\{\s*scroll-padding-bottom/);
  });

  it("lifts cart toasts while the mini-cart drawer is open", () => {
    const drawer = readFileSync(
      resolve(import.meta.dirname, "[locale]/(shop)/_components/cart/mini-cart-drawer-view.tsx"),
      "utf8",
    );
    expect(drawer).toContain("miniCartOpen");
    expect(css).toMatch(/:root\[data-mini-cart-open="on"\]\s+\.v-toaster\s*\{[\s\S]*70vh/);
  });
});
