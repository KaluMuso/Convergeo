import { describe, expect, it } from "vitest";

import {
  buildStickerUrl,
  canPrintSticker,
  displayStickerAddress,
  isStickerSize,
} from "./shop-sticker";

describe("buildStickerUrl", () => {
  it("adds utm_source=sticker and keeps the storefront path", () => {
    expect(buildStickerUrl("https://www.vergeo5.com/en/v/my-shop")).toBe(
      "https://www.vergeo5.com/en/v/my-shop?utm_source=sticker",
    );
  });

  it("replaces an existing utm_source instead of duplicating it", () => {
    expect(buildStickerUrl("https://www.vergeo5.com/en/v/x?utm_source=other&a=1")).toBe(
      "https://www.vergeo5.com/en/v/x?utm_source=sticker&a=1",
    );
  });

  it("refuses non-http(s) and malformed values", () => {
    expect(buildStickerUrl("javascript:alert(1)")).toBeNull();
    expect(buildStickerUrl("not a url")).toBeNull();
  });
});

describe("displayStickerAddress", () => {
  it("drops protocol, www and query", () => {
    expect(displayStickerAddress("https://www.vergeo5.com/en/v/my-shop?utm_source=sticker")).toBe(
      "vergeo5.com/en/v/my-shop",
    );
  });

  it("returns null for garbage", () => {
    expect(displayStickerAddress("nope")).toBeNull();
  });
});

describe("canPrintSticker", () => {
  it("only lets an active shop with a slug print", () => {
    expect(canPrintSticker({ status: "active", slug: "my-shop" })).toBe(true);
    expect(canPrintSticker({ status: "suspended", slug: "my-shop" })).toBe(false);
    expect(canPrintSticker({ status: "pending_kyc", slug: "my-shop" })).toBe(false);
    expect(canPrintSticker({ status: "draft", slug: "my-shop" })).toBe(false);
    expect(canPrintSticker({ status: "active", slug: "  " })).toBe(false);
  });
});

describe("isStickerSize", () => {
  it("accepts a5 and a6 only", () => {
    expect(isStickerSize("a5")).toBe(true);
    expect(isStickerSize("a6")).toBe(true);
    expect(isStickerSize("a4")).toBe(false);
    expect(isStickerSize(undefined)).toBe(false);
  });
});
