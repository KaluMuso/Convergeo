import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { glassClass } from "@vergeo/ui/src/glass";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (rel: string) => readFileSync(join(here, "..", "app", "[locale]", rel), "utf8");
const readComponent = (rel: string) => readFileSync(join(here, "..", rel), "utf8");

describe("customer glass surfaces", () => {
  it("maps shared glass variants", () => {
    expect(glassClass("bar")).toContain("v-glass--bar");
    expect(glassClass("card")).toContain("v-glass--card");
    expect(glassClass("overlay")).toContain("v-glass--overlay");
  });

  it("paints the sticky header solid black; drawers and lightbox keep glass", () => {
    const header = read("(shop)/_components/shop-header.tsx");
    expect(header).toContain('chromeClass("top")');
    expect(header).not.toContain("glassClass");
    expect(read("(shop)/_components/mega-menu/mobile-drawer.tsx")).toContain(
      'glassClass("overlay")',
    );
    expect(read("(shop)/_components/pdp/lightbox.tsx")).toContain("v-glass-scrim");
  });

  it("uses glass on trust status strips, not solid product price blocks", () => {
    expect(readComponent("components/customer-trust-strip.tsx")).toContain('glassClass("strip")');
    expect(readComponent("components/customer-trust-strip.tsx")).not.toContain("bg-surface");
    const stickyCta = read("(shop)/s/[slug]/_components/service-sticky-cta.tsx");
    expect(stickyCta).toMatch(/bg-surface\/95/);
    expect(stickyCta).not.toContain("glassClass");
  });

  it("keeps PDP sticky prices on a solid panel inside the glass bar", () => {
    const stickyAtc = read("(shop)/_components/pdp/sticky-mobile-atc.tsx");
    expect(stickyAtc).toContain('glassClass("bar-bottom")');
    expect(stickyAtc).toContain('data-testid="pdp-sticky-price-panel"');
    expect(stickyAtc).toMatch(/bg-surface/);
  });
});
