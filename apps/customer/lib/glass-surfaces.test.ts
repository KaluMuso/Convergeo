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

  it("paints sticky header, nav drawer and sticky bars solid black; the lightbox keeps glass", () => {
    const header = read("(shop)/_components/shop-header.tsx");
    expect(header).toContain('chromeClass("top")');
    expect(header).not.toContain("glassClass");
    expect(read("(shop)/_components/mega-menu/mobile-drawer.tsx")).toContain('chromeClass("side")');
    expect(read("(shop)/_components/pdp/section-nav.tsx")).toContain('chromeClass("top")');
    expect(read("clips/_components/clips-feed.tsx")).toContain('chromeClass("top")');
    expect(read("(shop)/_components/plp/facet-panel.tsx")).toContain('chromeClass("sheet")');
    expect(read("(shop)/_components/pdp/lightbox.tsx")).toContain('chromeClass("top")');
    expect(read("(shop)/_components/pdp/lightbox.tsx")).toContain('glassClass("card")');
    expect(read("(shop)/_components/pdp/lightbox.tsx")).toContain("v-glass-scrim");
  });

  it("uses glass on trust status strips, not solid product price blocks", () => {
    expect(readComponent("components/customer-trust-strip.tsx")).toContain('glassClass("strip")');
    expect(readComponent("components/customer-trust-strip.tsx")).not.toContain("bg-surface");
    const stickyCta = read("(shop)/s/[slug]/_components/service-sticky-cta.tsx");
    expect(stickyCta).toContain('chromeClass("bottom")');
    expect(stickyCta).not.toMatch(/backdrop-blur|bg-surface\/95|glassClass/);
  });

  it("keeps PDP sticky prices on a solid panel inside the black bar", () => {
    const stickyAtc = read("(shop)/_components/pdp/sticky-mobile-atc.tsx");
    expect(stickyAtc).toContain('chromeClass("bottom")');
    expect(stickyAtc).toContain('data-testid="pdp-sticky-price-panel"');
    expect(stickyAtc).toMatch(/bg-surface/);
  });
});
