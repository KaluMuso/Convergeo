import { describe, expect, it } from "vitest";

import {
  buildOgImageRelativeUrl,
  normalizeOgImageSlug,
  parseOgImageQuery,
} from "./opengraph-image-query";

describe("parseOgImageQuery", () => {
  it("accepts home without slug", () => {
    expect(parseOgImageQuery(new URLSearchParams("type=home"))).toEqual({ kind: "home" });
  });

  it("requires a valid slug for entity types", () => {
    expect(parseOgImageQuery(new URLSearchParams("type=product&slug=itel-a70"))).toEqual({
      kind: "entity",
      type: "product",
      slug: "itel-a70",
    });
    expect(parseOgImageQuery(new URLSearchParams("type=product"))).toEqual({ kind: "invalid" });
    expect(parseOgImageQuery(new URLSearchParams("type=product&slug=Bad_Slug"))).toEqual({
      kind: "invalid",
    });
  });

  it("ignores name and price params", () => {
    const parsed = parseOgImageQuery(
      new URLSearchParams("type=product&slug=itel-a70&name=Forged&price=K999"),
    );
    expect(parsed).toEqual({ kind: "entity", type: "product", slug: "itel-a70" });
  });

  it("rejects unknown types and missing type", () => {
    expect(parseOgImageQuery(new URLSearchParams(""))).toEqual({ kind: "invalid" });
    expect(parseOgImageQuery(new URLSearchParams("type=deals"))).toEqual({ kind: "invalid" });
  });
});

describe("normalizeOgImageSlug", () => {
  it("lowercases and caps length", () => {
    expect(normalizeOgImageSlug("Itel-A70")).toBe("itel-a70");
    expect(normalizeOgImageSlug("a".repeat(65))).toBeNull();
  });
});

describe("buildOgImageRelativeUrl", () => {
  it("builds type-only and type+slug paths", () => {
    expect(buildOgImageRelativeUrl("en", { type: "home" })).toBe("/en/opengraph-image?type=home");
    expect(buildOgImageRelativeUrl("fr", { type: "shop", slug: "acme" })).toBe(
      "/fr/opengraph-image?type=shop&slug=acme",
    );
  });
});
