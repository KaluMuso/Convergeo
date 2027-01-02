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
    expect(parseOgImageQuery(new URLSearchParams("type=product&slug=../admin"))).toEqual({
      kind: "invalid",
    });
    expect(parseOgImageQuery(new URLSearchParams("type=shop&slug=bad_slug"))).toEqual({
      kind: "invalid",
    });
    expect(parseOgImageQuery(new URLSearchParams("type=product&slug=brand_slug-1"))).toEqual({
      kind: "entity",
      type: "product",
      slug: "brand_slug-1",
    });
  });

  it("accepts long catalog slugs and service UUIDs", () => {
    const longProduct = `${"a".repeat(80)}-12`;
    expect(parseOgImageQuery(new URLSearchParams(`type=event&slug=${longProduct}`))).toEqual({
      kind: "entity",
      type: "event",
      slug: longProduct,
    });
    const serviceId = "550e8400-e29b-41d4-a716-446655440000";
    expect(parseOgImageQuery(new URLSearchParams(`type=service&slug=${serviceId}`))).toEqual({
      kind: "entity",
      type: "service",
      slug: serviceId,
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
  it("normalizes per entity contract", () => {
    expect(normalizeOgImageSlug("Itel-A70", "product")).toBe("Itel-A70");
    expect(normalizeOgImageSlug("Acme-Shop", "shop")).toBe("acme-shop");
    expect(normalizeOgImageSlug("a".repeat(81), "shop")).toBeNull();
    expect(normalizeOgImageSlug("a".repeat(121), "product")).toBeNull();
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
