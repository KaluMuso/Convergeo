import { describe, expect, it } from "vitest";

import { defaultSocialImages, SOCIAL_IMAGE_HEIGHT, SOCIAL_IMAGE_WIDTH } from "./social-image";

describe("defaultSocialImages", () => {
  it("points each locale at its own OpenGraph route with 1200x630 dimensions", () => {
    for (const locale of ["en", "fr", "nya", "bem"]) {
      const [image] = defaultSocialImages(locale);
      expect(image?.url).toBe(`/${locale}/opengraph-image?type=home`);
      expect(image?.width).toBe(SOCIAL_IMAGE_WIDTH);
      expect(image?.height).toBe(SOCIAL_IMAGE_HEIGHT);
    }
  });
});
