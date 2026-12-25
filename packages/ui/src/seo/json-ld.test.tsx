import { DEFAULT_LOCALE, SEO_INDEXABLE_LOCALES } from "@vergeo/i18n";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  buildBreadcrumbListJsonLd,
  buildCanonicalAlternates,
  buildEventJsonLd,
  buildLocalBusinessJsonLd,
  buildOrganizationJsonLd,
  buildProductJsonLd,
  buildLocaleCanonical,
  buildSearchActionUrlTemplate,
  buildWebSiteJsonLd,
  canBuildProductJsonLd,
  getSiteUrl,
  JsonLdScript,
  ngweeToZmwDecimal,
  serializeJsonLd,
  stripCanonicalParams,
} from "./json-ld";

describe("ngweeToZmwDecimal", () => {
  it("converts 123456 ngwee to 1234.56 ZMW", () => {
    expect(ngweeToZmwDecimal(123456)).toBe("1234.56");
  });

  it("handles odd ngwee (single-digit minor units)", () => {
    expect(ngweeToZmwDecimal(100)).toBe("1.00");
    expect(ngweeToZmwDecimal(105)).toBe("1.05");
    expect(ngweeToZmwDecimal(1)).toBe("0.01");
  });

  it("handles zero", () => {
    expect(ngweeToZmwDecimal(0)).toBe("0.00");
  });

  it("rejects non-integer ngwee", () => {
    expect(() => ngweeToZmwDecimal(12.34)).toThrow(/integer/);
  });
});

describe("stripCanonicalParams", () => {
  it("strips query params from canonical paths", () => {
    expect(stripCanonicalParams("/en/c/electronics?sort=cheapest&min_price=1000")).toBe(
      "/en/c/electronics",
    );
  });

  it("strips hash fragments", () => {
    expect(stripCanonicalParams("/en/search?q=phone#results")).toBe("/en/search");
  });
});

describe("buildLocaleCanonical", () => {
  it("builds locale-prefixed paths without params", () => {
    expect(buildLocaleCanonical("en", "p", "itel-a70")).toBe("/en/p/itel-a70");
    expect(buildLocaleCanonical("bem", "supplies")).toBe("/bem/supplies");
  });
});

describe("buildCanonicalAlternates", () => {
  it("self-canonicalises unapproved locales but omits them from hreflang / x-default", () => {
    const alternates = buildCanonicalAlternates("bem", "p", "itel-a70");
    expect(alternates.canonical).toBe("/bem/p/itel-a70");
    expect(alternates.languages).toBeDefined();
    const languages = alternates.languages as Record<string, string>;
    for (const locale of SEO_INDEXABLE_LOCALES) {
      expect(languages[locale]).toBe(`https://vergeo5.com/${locale}/p/itel-a70`);
    }
    expect(languages.bem).toBeUndefined();
    expect(languages.nya).toBeUndefined();
    expect(languages["x-default"]).toBe(`https://vergeo5.com/${DEFAULT_LOCALE}/p/itel-a70`);
  });

  it("emits hreflang only for SEO-published locales by default", () => {
    const alternates = buildCanonicalAlternates("en", "p", "itel-a70");
    const languages = alternates.languages as Record<string, string>;
    expect(Object.keys(languages).sort()).toEqual([...SEO_INDEXABLE_LOCALES, "x-default"].sort());
    expect(languages.bem).toBeUndefined();
    expect(languages.nya).toBeUndefined();
  });

  it("omits locales that do not serve the page and still strips unapproved SEO locales", () => {
    const alternates = buildCanonicalAlternates("en", "p", "itel-a70", {
      availableLocales: ["en", "fr", "bem"],
    });
    const languages = alternates.languages as Record<string, string>;
    expect(Object.keys(languages).sort()).toEqual(["en", "fr", "x-default"].sort());
    expect(languages.bem).toBeUndefined();
    expect(languages["x-default"]).toBe("https://vergeo5.com/en/p/itel-a70");
  });
});

describe("buildProductJsonLd", () => {
  it("maps multi-vendor AggregateOffer with exact ZMW decimal prices", () => {
    const input = {
      name: "Itel A70",
      slug: "itel-a70",
      locale: "en",
      brand: "Itel",
      imageUrls: ["https://res.cloudinary.com/demo/image/upload/itel.jpg"],
      offers: [
        {
          priceNgwee: 123450,
          inStock: true,
          sellerName: "Tech Hub Lusaka",
        },
        {
          priceNgwee: 125000,
          inStock: false,
          sellerName: "Mobile World",
        },
      ],
    };
    expect(canBuildProductJsonLd(input)).toBe(true);
    const jsonLd = buildProductJsonLd(input);

    expect(jsonLd["@type"]).toBe("Product");
    expect(jsonLd.name).toBe("Itel A70");
    expect(jsonLd.brand).toEqual({ "@type": "Brand", name: "Itel" });
    expect(jsonLd.aggregateRating).toBeUndefined();
    const offers = jsonLd.offers as Record<string, unknown>;
    expect(offers["@type"]).toBe("AggregateOffer");
    expect(offers.lowPrice).toBe("1234.50");
    expect(offers.highPrice).toBe("1250.00");
    expect(offers.priceCurrency).toBe("ZMW");
    expect(offers.offerCount).toBe(2);
    expect(offers.availability).toBe("https://schema.org/InStock");
  });

  it("refuses Product JSON-LD without real image or seller offers", () => {
    expect(
      canBuildProductJsonLd({
        name: "Itel A70",
        slug: "itel-a70",
        locale: "en",
        offers: [],
      }),
    ).toBe(false);
    expect(
      canBuildProductJsonLd({
        name: "Itel A70",
        slug: "itel-a70",
        locale: "en",
        imageUrls: ["https://example.com/a.jpg"],
        offers: [{ priceNgwee: 100, inStock: true, sellerName: "" }],
      }),
    ).toBe(false);
  });

  it("emits AggregateRating only when genuine rating_avg / rating_count are provided", () => {
    const withRating = buildProductJsonLd({
      name: "Itel A70",
      slug: "itel-a70",
      locale: "en",
      imageUrls: ["https://res.cloudinary.com/demo/image/upload/itel.jpg"],
      offers: [{ priceNgwee: 100_000, inStock: true, sellerName: "Tech Hub" }],
      aggregateRating: { ratingValue: 4.5, reviewCount: 12 },
    });
    expect(withRating.aggregateRating).toEqual({
      "@type": "AggregateRating",
      ratingValue: 4.5,
      reviewCount: 12,
      bestRating: 5,
      worstRating: 1,
    });

    const withoutRating = buildProductJsonLd({
      name: "Itel A70",
      slug: "itel-a70",
      locale: "en",
      imageUrls: ["https://res.cloudinary.com/demo/image/upload/itel.jpg"],
      offers: [{ priceNgwee: 100_000, inStock: true, sellerName: "Tech Hub" }],
      aggregateRating: null,
    });
    expect(withoutRating.aggregateRating).toBeUndefined();
  });
});

describe("buildOrganizationJsonLd / buildWebSiteJsonLd", () => {
  it("builds Organization without fabricating logo or socials", () => {
    const jsonLd = buildOrganizationJsonLd({ name: "Convergeo" });
    expect(jsonLd).toEqual({
      "@context": "https://schema.org",
      "@type": "Organization",
      name: "Convergeo",
      url: "https://vergeo5.com",
    });
    expect(jsonLd.logo).toBeUndefined();
  });

  it("builds WebSite SearchAction from a real search urlTemplate", () => {
    const template = buildSearchActionUrlTemplate("en");
    expect(template).toBe("https://vergeo5.com/en/search?q={search_term_string}");
    const jsonLd = buildWebSiteJsonLd({
      name: "Convergeo",
      searchUrlTemplate: template,
    });
    expect(jsonLd["@type"]).toBe("WebSite");
    const action = jsonLd.potentialAction as Record<string, unknown>;
    expect(action["@type"]).toBe("SearchAction");
    expect((action.target as Record<string, unknown>).urlTemplate).toBe(template);
  });
});

describe("buildLocalBusinessJsonLd", () => {
  it("matches LocalBusiness golden shape", () => {
    const jsonLd = buildLocalBusinessJsonLd({
      name: "Tech Hub Lusaka",
      slug: "tech-hub-lusaka",
      locale: "en",
      description: "Electronics retailer",
      landmark: "East Park Mall",
      lat: -15.4167,
      lng: 28.2833,
      aggregateRating: { ratingValue: 4.5, reviewCount: 12 },
    });

    expect(jsonLd).toMatchObject({
      "@context": "https://schema.org",
      "@type": "LocalBusiness",
      name: "Tech Hub Lusaka",
      url: "https://vergeo5.com/en/v/tech-hub-lusaka",
      geo: {
        "@type": "GeoCoordinates",
        latitude: -15.4167,
        longitude: 28.2833,
      },
      aggregateRating: {
        "@type": "AggregateRating",
        ratingValue: 4.5,
        reviewCount: 12,
      },
    });
  });
});

describe("buildEventJsonLd", () => {
  it("matches Event golden shape with ticket offers", () => {
    const jsonLd = buildEventJsonLd({
      name: "Zed Summer Festival",
      slug: "zed-summer-festival",
      locale: "en",
      venue: "Lusaka Showgrounds",
      instances: [{ startsAt: "2026-08-15T18:00:00+02:00" }],
      ticketTypes: [
        {
          name: "General Admission",
          priceNgwee: 15000,
          isFree: false,
          isSoldOut: false,
        },
      ],
      organiserName: "Zed Events",
      isFree: false,
    });

    expect(jsonLd).toMatchObject({
      "@type": "Event",
      name: "Zed Summer Festival",
      startDate: "2026-08-15T18:00:00+02:00",
      organizer: {
        "@type": "Organization",
        name: "Zed Events",
      },
    });

    const offers = jsonLd.offers as Record<string, unknown>;
    expect(offers.price).toBe("150.00");
    expect(offers.priceCurrency).toBe("ZMW");
  });
});

describe("buildBreadcrumbListJsonLd", () => {
  it("builds home → category → product breadcrumbs", () => {
    const jsonLd = buildBreadcrumbListJsonLd("en", [
      { name: "Home", path: "" },
      { name: "Electronics", path: "c/electronics" },
      { name: "Itel A70", path: "p/itel-a70" },
    ]);

    const items = jsonLd.itemListElement as Array<Record<string, unknown>>;
    expect(items).toHaveLength(3);
    expect(items[0]).toMatchObject({
      position: 1,
      name: "Home",
      item: "https://vergeo5.com/en",
    });
    expect(items[1]).toMatchObject({
      position: 2,
      name: "Electronics",
      item: "https://vergeo5.com/en/c/electronics",
    });
    expect(items[2]).toMatchObject({
      position: 3,
      name: "Itel A70",
      item: "https://vergeo5.com/en/p/itel-a70",
    });
  });
});

describe("getSiteUrl plane safety", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("keeps the production origin on the production plane (or unset)", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "production");
    expect(getSiteUrl()).toBe("https://vergeo5.com");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "");
    expect(getSiteUrl()).toBe("https://vergeo5.com");
  });

  it("never emits the production origin on staging/preview/development", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "");
    vi.stubEnv("VERCEL_URL", "vergeo5-git-fix-team.vercel.app");
    for (const plane of ["staging", "preview"]) {
      vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", plane);
      expect(getSiteUrl()).toBe("https://vergeo5-git-fix-team.vercel.app");
    }
    vi.stubEnv("VERCEL_URL", "");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "staging");
    expect(getSiteUrl()).not.toContain("vergeo5.com");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "development");
    expect(getSiteUrl()).toBe("http://localhost:3000");
  });

  it("lets NEXT_PUBLIC_SITE_URL win on every plane", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://staging.example.test");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "staging");
    expect(getSiteUrl()).toBe("https://staging.example.test");
  });
});

describe("serializeJsonLd (script-tag safe)", () => {
  const hostile = {
    name: 'Shop </script><script>alert(1)</script> & <!-- x --> "q"',
    description: "line\u2028break\u2029end > less < amp &",
    nested: [{ text: "</SCRIPT>" }],
  };

  it("never emits a raw <, >, & or line-separator character", () => {
    const out = serializeJsonLd(hostile);
    expect(out).not.toMatch(/[<>&\u2028\u2029]/);
    expect(out.toLowerCase()).not.toContain("</script");
  });

  it("parses back to exactly the same values", () => {
    expect(JSON.parse(serializeJsonLd(hostile))).toEqual(hostile);
    expect(JSON.parse(serializeJsonLd([{ a: "1 < 2" }]))).toEqual([{ a: "1 < 2" }]);
  });

  it("leaves plain data unchanged", () => {
    const plain = { "@type": "Product", name: "Tomatoes", price: "12.50" };
    expect(serializeJsonLd(plain)).toBe(JSON.stringify(plain));
  });

  it("JsonLdScript renders a single script whose HTML cannot be closed early", () => {
    const html = renderToStaticMarkup(<JsonLdScript data={hostile} />);
    expect(html.match(/<script/g)).toHaveLength(1);
    expect(html.match(/<\/script>/g)).toHaveLength(1);
    expect(html.endsWith("</script>")).toBe(true);
    const body = html.slice(html.indexOf(">") + 1, html.lastIndexOf("</script>"));
    expect(JSON.parse(body)).toEqual(hostile);
  });
});
