import { afterEach, describe, expect, it, vi } from "vitest";

import { LOCALES, PUBLIC_LOCALES } from "./locales";
import {
  isSeoIndexableLocale,
  listSeoIndexableLocales,
  resolveSeoAlternateLocales,
  robotsForLocalePublication,
  SEO_INDEXABLE_LOCALES,
} from "./seo-publication";

describe("SEO_INDEXABLE_LOCALES publication policy", () => {
  it("keeps en/fr/bem/nya published and leaves zh routable but unpublished", () => {
    expect([...SEO_INDEXABLE_LOCALES]).toEqual(["en", "fr", "bem", "nya"]);
    expect(listSeoIndexableLocales()).toEqual(["en", "fr", "bem", "nya"]);

    for (const locale of LOCALES) {
      expect(typeof locale).toBe("string");
    }
    expect(LOCALES).toEqual(expect.arrayContaining(["bem", "nya", "en", "fr", "zh"]));
    expect(PUBLIC_LOCALES).toEqual(["en", "bem", "nya", "fr"]);

    expect(isSeoIndexableLocale("en")).toBe(true);
    expect(isSeoIndexableLocale("fr")).toBe(true);
    expect(isSeoIndexableLocale("bem")).toBe(true);
    expect(isSeoIndexableLocale("nya")).toBe(true);
    expect(isSeoIndexableLocale("zh")).toBe(false);
  });

  it("omits unapproved locales from alternate resolution even if requested", () => {
    expect(resolveSeoAlternateLocales()).toEqual(["en", "fr", "bem", "nya"]);
    expect(resolveSeoAlternateLocales([...LOCALES])).toEqual(["en", "bem", "nya", "fr"]);
    expect(resolveSeoAlternateLocales(["en", "bem", "fr", "nya", "zh"])).toEqual([
      "en",
      "bem",
      "fr",
      "nya",
    ]);
    expect(resolveSeoAlternateLocales(["zh"])).toEqual([]);
  });

  it("applies noindex,follow for zh and allows index for approved locales", () => {
    expect(robotsForLocalePublication("en")).toEqual({ index: true, follow: true });
    expect(robotsForLocalePublication("bem")).toEqual({ index: true, follow: true });
    expect(robotsForLocalePublication("nya")).toEqual({ index: true, follow: true });
    expect(robotsForLocalePublication("zh")).toEqual({ index: false, follow: true });
  });
});

describe("approved locale transition", () => {
  afterEach(() => {
    vi.resetModules();
  });

  it("documents that extending SEO_INDEXABLE_LOCALES is the flip switch", async () => {
    expect(resolveSeoAlternateLocales(["en", "fr", "zh", "bem"])).toContain("bem");
    expect(SEO_INDEXABLE_LOCALES).toContain("bem");
    expect(SEO_INDEXABLE_LOCALES).toContain("nya");
  });
});
