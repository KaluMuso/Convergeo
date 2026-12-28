import { describe, expect, it } from "vitest";

import { HOME_HERO_FALLBACK_SLIDES } from "./home-hero-slides";

describe("home hero fallback slides imagery", () => {
  it("omits the office-stationery photo until a replacement asset is ready", () => {
    const office = HOME_HERO_FALLBACK_SLIDES.find((slide) => slide.key === "office");
    expect(office).toBeDefined();
    expect(office?.publicId).toBeUndefined();
    expect(office?.categorySlug).toBe("office-stationery");
  });
});
