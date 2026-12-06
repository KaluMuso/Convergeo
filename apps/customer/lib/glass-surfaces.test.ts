import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { glassClass } from "@vergeo/ui/src/glass";
import { describe, expect, it } from "vitest";

const appRoot = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel: string) => readFileSync(join(appRoot, rel), "utf8");

describe("customer glass surfaces", () => {
  it("exposes the shared glass variants", () => {
    expect(glassClass("bar")).toContain("v-glass--bar");
    expect(glassClass("overlay")).toContain("v-glass--overlay");
    expect(glassClass("card")).toContain("v-glass--card");
  });

  it("paints storefront chrome and status strips with glass utilities", () => {
    expect(read("app/[locale]/(shop)/_components/shop-header.tsx")).toContain('glassClass("bar")');
    expect(read("components/customer-trust-strip.tsx")).toContain('glassClass("card")');
    expect(read("app/[locale]/(shop)/_components/pdp/section-nav.tsx")).toContain(
      'glassClass("bar")',
    );
    expect(read("app/[locale]/clips/_components/clips-feed.tsx")).toContain('glassClass("bar")');
  });

  it("keeps solid surfaces on buy box and sticky price bars", () => {
    expect(read("app/[locale]/(shop)/_components/pdp/buy-box.tsx")).toMatch(/bg-surface/);
    expect(read("app/[locale]/(shop)/_components/pdp/buy-box.tsx")).not.toContain("glassClass");
    expect(read("app/[locale]/(shop)/_components/pdp/sticky-mobile-atc.tsx")).toMatch(/bg-surface/);
    expect(read("app/[locale]/(shop)/_components/pdp/sticky-mobile-atc.tsx")).not.toContain(
      "glassClass",
    );
  });

  it("does not duplicate ad-hoc header blur in globals.css", () => {
    const css = read("app/globals.css");
    expect(css).not.toMatch(/backdrop-filter:\s*blur\(10px\)/);
    expect(css).not.toMatch(/\[data-testid="app-header"\]\[data-compact="true"\]/);
  });
});
