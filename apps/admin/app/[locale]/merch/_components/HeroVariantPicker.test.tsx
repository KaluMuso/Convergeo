// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { HeroVariantPicker } from "./HeroVariantPicker";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

// Regression: choosing the "carousel" tile used to crash the whole picker
// because HeroCarousel was mounted with no slides (slides.length of undefined).
describe("HeroVariantPicker", () => {
  it("renders every variant tile including carousel without throwing", () => {
    const html = renderToStaticMarkup(
      <HeroVariantPicker
        variants={[
          { variant_key: "editorial-light", label: "Editorial" },
          { variant_key: "gradient-dark", label: "Gradient" },
          { variant_key: "carousel", label: "Carousel" },
          { variant_key: "something-new", label: "Other" },
        ]}
        selected="carousel"
        onSelect={() => {}}
      />,
    );
    expect(html).toContain("Carousel");
    expect(html).toContain('aria-pressed="true"');
  });
});
