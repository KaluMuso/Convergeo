// @vitest-environment jsdom
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { HeroVariantPicker } from "./HeroVariantPicker";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

// A style the site no longer knows must still draw a tile, as the default hero.
describe("HeroVariantPicker", () => {
  it("renders every variant tile, unknown ones included", () => {
    const html = renderToStaticMarkup(
      <HeroVariantPicker
        variants={[
          { variant_key: "editorial-light", label: "Editorial" },
          { variant_key: "gradient-dark", label: "Gradient" },
          { variant_key: "something-new", label: "Other" },
        ]}
        selected="something-new"
        onSelect={() => {}}
      />,
    );
    expect(html).toContain("Other");
    expect(html).toContain('aria-pressed="true"');
  });
});
