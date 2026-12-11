import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromeClass } from "@vergeo/ui/src/chrome";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (rel: string) => readFileSync(join(here, "..", "app", "[locale]", rel), "utf8");
const readComponent = (rel: string) => readFileSync(join(here, "..", rel), "utf8");
const readPkgCss = () =>
  readFileSync(join(here, "..", "..", "..", "packages", "ui", "src", "styles", "base.css"), "utf8");

describe("customer chrome surfaces", () => {
  it("maps shared chrome variants", () => {
    expect(chromeClass("bar")).toContain("v-chrome--bar");
    expect(chromeClass("bar-bottom")).toContain("v-chrome--bar-bottom");
    expect(chromeClass("sidebar")).toContain("v-chrome--sidebar");
  });

  it("uses chrome on header, bottom bars, and sidebars (not backdrop blur)", () => {
    expect(read("(shop)/_components/shop-header.tsx")).toContain('chromeClass("bar")');
    expect(read("(shop)/_components/pdp/sticky-mobile-atc.tsx")).toContain(
      'chromeClass("bar-bottom")',
    );
    expect(read("(shop)/_components/mega-menu/mobile-drawer.tsx")).toContain(
      'chromeClass("sidebar")',
    );
    expect(read("(shop)/_components/plp/facet-panel.tsx")).toContain('chromeClass("sidebar")');

    const chromeCss = readPkgCss();
    expect(chromeCss).toMatch(/\.v-chrome \{[^}]*backdrop-filter: none/);
    expect(chromeCss).not.toMatch(/\.v-chrome[^}]*backdrop-filter: blur/);
  });

  it("keeps glass for floats over media and trust strips", () => {
    expect(read("(shop)/_components/pdp/lightbox.tsx")).toContain("v-glass-scrim");
    expect(read("(shop)/_components/pdp/lightbox.tsx")).toContain('glassClass("card")');
    expect(readComponent("components/customer-trust-strip.tsx")).toContain('glassClass("strip")');
  });

  it("uses a chrome CTA on the facet sidebar primary action", () => {
    expect(read("(shop)/_components/plp/facet-panel.tsx")).toContain("v-chrome-cta");
  });
});
