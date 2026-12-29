import { describe, expect, it } from "vitest";

import {
  buildOgImageRelativeUrl,
  normalizeOgImageSlug,
  OG_CATALOG_SLUG_MAX_LENGTH,
  parseOgImageQuery,
} from "./opengraph-image-query";

const SERVICE_UUID = "00000000-0000-4000-8000-000000000001";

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
    expect(parseOgImageQuery(new URLSearchParams("type=product&slug=../admin"))).toEqual({
      kind: "invalid",
    });
  });

  it("accepts catalog slugs with underscores and unicode letters", () => {
    expect(parseOgImageQuery(new URLSearchParams("type=product&slug=Bad_Slug"))).toEqual({
      kind: "entity",
      type: "product",
      slug: "bad_slug",
    });
    expect(parseOgImageQuery(new URLSearchParams("type=event&slug=bwatu-wa-ntchito"))).toEqual({
      kind: "entity",
      type: "event",
      slug: "bwatu-wa-ntchito",
    });
  });

  it("accepts service UUID slugs", () => {
    expect(parseOgImageQuery(new URLSearchParams(`type=service&slug=${SERVICE_UUID}`))).toEqual({
      kind: "entity",
      type: "service",
      slug: SERVICE_UUID,
    });
    expect(parseOgImageQuery(new URLSearchParams("type=service&slug=not-a-uuid"))).toEqual({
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
  it("lowercases product slugs and caps catalog length", () => {
    expect(normalizeOgImageSlug("Itel-A70", "product")).toBe("itel-a70");
    expect(normalizeOgImageSlug("a".repeat(OG_CATALOG_SLUG_MAX_LENGTH + 1), "product")).toBeNull();
  });

  it("keeps verify shop slug rules for shops", () => {
    expect(normalizeOgImageSlug("  Lusaka-Electronics  ", "shop")).toBe("lusaka-electronics");
    expect(normalizeOgImageSlug("bad slug", "shop")).toBeNull();
    expect(normalizeOgImageSlug("a".repeat(65), "shop")).toBeNull();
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
