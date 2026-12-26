import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const source = (path: string): string =>
  readFileSync(fileURLToPath(new URL(path, import.meta.url)), "utf8");

/**
 * The entrance classes start their element invisible, and they run before the page
 * is interactive. Around the main picture that holds back the largest paint by
 * more than a second on a slow phone, so these containers must not carry one.
 */
describe("the main picture paints at once", () => {
  const ENTRANCE = /\b(motion-rise|motion-rise-slow|motion-fade|motion-stagger|animate-page-in)\b/;

  it("has no entrance class on the home hero", () => {
    const hero = source("./_components/home-hero-carousel.tsx");
    expect(hero).toContain("<HeroCarousel");
    expect(hero).not.toMatch(ENTRANCE);
  });

  it("has no entrance class on the product page", () => {
    const page = source("./p/[slug]/page.tsx");
    expect(page).toContain('id="pdp-top"');
    expect(page).not.toMatch(ENTRANCE);
  });

  it.each(["./l/[id]/page.tsx", "./supplies/[id]/page.tsx"])(
    "has no entrance class on %s",
    (path) => {
      const page = source(path);
      expect(page).toContain("<StandaloneListingBody");
      expect(page).not.toMatch(ENTRANCE);
    },
  );
});
