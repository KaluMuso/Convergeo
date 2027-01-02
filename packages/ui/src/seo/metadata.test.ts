import { describe, expect, it } from "vitest";

import { buildOgImageUrl, buildSocialMetadata } from "./metadata";

describe("buildOgImageUrl", () => {
  it("builds an absolute OG image URL with type and slug", () => {
    expect(buildOgImageUrl("en", { type: "product", slug: "itel-a70" })).toBe(
      "https://vergeo5.com/en/opengraph-image?type=product&slug=itel-a70",
    );
  });

  it("supports home type only", () => {
    expect(buildOgImageUrl("fr", { type: "home" })).toBe(
      "https://vergeo5.com/fr/opengraph-image?type=home",
    );
  });

  it("omits query string when no params", () => {
    expect(buildOgImageUrl("fr")).toBe("https://vergeo5.com/fr/opengraph-image");
  });
});

describe("buildSocialMetadata", () => {
  it("returns openGraph with siteName and twitter summary_large_image", () => {
    const social = buildSocialMetadata({
      title: "Itel A70",
      description: "Shop Itel A70 on Convergeo",
      locale: "en",
      url: "/en/p/itel-a70",
      imageUrl: "/en/opengraph-image?type=product&slug=itel-a70",
    });

    expect(social.openGraph?.siteName).toBe("Convergeo");
    expect(social.openGraph?.url).toBe("https://vergeo5.com/en/p/itel-a70");
    expect(social.twitter).toEqual(
      expect.objectContaining({
        card: "summary_large_image",
        title: "Itel A70",
      }),
    );
    expect(social.openGraph?.images).toEqual([
      { url: "https://vergeo5.com/en/opengraph-image?type=product&slug=itel-a70" },
    ]);
  });
});
