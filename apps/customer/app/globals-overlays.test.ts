import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(resolve(import.meta.dirname, path), "utf8");

// jsdom has no layout, so these pin the rules that keep fixed things from
// covering each other on phones.
describe("customer fixed overlays", () => {
  const css = read("globals.css");

  it.each([
    "[locale]/(shop)/_components/pdp/sticky-mobile-atc.tsx",
    "[locale]/(shop)/e/[slug]/_components/event-sticky-cta.tsx",
    "[locale]/(shop)/s/[slug]/_components/service-sticky-cta.tsx",
  ])("%s makes room under the footer", (component) => {
    expect(read(component)).toContain("data-bottom-bar");
    expect(css).toContain("body:has([data-bottom-bar]) .v-footer::after");
  });

  it("lifts back to top above the Ask button", () => {
    expect(read("[locale]/(shop)/_components/back-to-top.tsx")).toContain("v-back-to-top");
    expect(css).toMatch(/\.v-back-to-top \{\s*bottom: calc\(8\.5rem/);
  });

  it("opens the photo viewer above the tab bar and the floating buttons", () => {
    expect(read("[locale]/(shop)/_components/pdp/lightbox.tsx")).toContain("z-[60]");
  });
});
