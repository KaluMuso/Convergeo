import { afterEach, describe, expect, it, vi } from "vitest";

import {
  NormalizeError,
  isHeicLike,
  needsReencode,
  normalizeListingImage,
} from "./normalize-listing-image";

const file = (name: string, type: string, size = 10) =>
  new File([new Uint8Array(size)], name, { type });

describe("needsReencode", () => {
  it("passes native formats under 10 MB", () => {
    expect(needsReencode(file("a.jpg", "image/jpeg"))).toBe(false);
  });
  it("re-encodes HEIC, JFIF, GIF and empty-type files", () => {
    expect(needsReencode(file("a.heic", "image/heic"))).toBe(true);
    expect(needsReencode(file("a.jfif", ""))).toBe(true);
    expect(needsReencode(file("a.gif", "image/gif"))).toBe(true);
  });
  it("re-encodes files over 10 MB", () => {
    expect(needsReencode({ name: "a.jpg", type: "image/jpeg", size: 10_485_761 })).toBe(true);
  });
  it("detects HEIC by extension", () => {
    expect(isHeicLike(file("IMG.HEIC", ""))).toBe(true);
  });
});

describe("normalizeListingImage", () => {
  afterEach(() => vi.unstubAllGlobals());

  function stubCanvas(blobSize: (calls: number) => number) {
    let calls = 0;
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn(async () => ({ width: 4000, height: 3000, close: vi.fn() })),
    );
    vi.spyOn(document, "createElement").mockImplementation(((tag: string) => {
      if (tag !== "canvas") return document.createElementNS("http://www.w3.org/1999/xhtml", tag);
      return {
        width: 0,
        height: 0,
        getContext: () => ({
          fillRect: vi.fn(),
          drawImage: vi.fn(),
          fillStyle: "",
        }),
        toBlob: (cb: (b: Blob | null) => void) => {
          calls += 1;
          cb(new Blob([new Uint8Array(blobSize(calls))], { type: "image/jpeg" }));
        },
      };
    }) as never);
  }

  it("converts a GIF to a JPEG", async () => {
    stubCanvas(() => 1000);
    const out = await normalizeListingImage(file("x.gif", "image/gif"));
    expect(out.type).toBe("image/jpeg");
    expect(out.name).toBe("x.jpg");
  });

  it("shrinks an oversize photo until it fits", async () => {
    stubCanvas((n) => (n < 3 ? 11_000_000 : 2_000_000));
    const big = file("big.jpg", "image/jpeg", 10_485_761);
    const out = await normalizeListingImage(big);
    expect(out.size).toBe(2_000_000);
  });

  it("throws encode_failed when it can never fit", async () => {
    stubCanvas(() => 11_000_000);
    await expect(normalizeListingImage(file("x.gif", "image/gif"))).rejects.toBeInstanceOf(
      NormalizeError,
    );
  });

  it("leaves non-images alone so validation reports invalid_type", async () => {
    const pdf = file("a.pdf", "application/pdf");
    expect(await normalizeListingImage(pdf)).toBe(pdf);
  });
});
