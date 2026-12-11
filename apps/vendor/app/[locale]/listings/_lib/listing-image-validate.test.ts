import { describe, expect, it, vi, afterEach } from "vitest";

import {
  validateListingImageDimensions,
  validateListingImageFileMeta,
} from "./listing-image-validate";

describe("validateListingImageFileMeta", () => {
  it("rejects non-image types", () => {
    expect(validateListingImageFileMeta({ type: "application/pdf", size: 100 })).toBe(
      "invalid_type",
    );
  });

  it("rejects oversize files", () => {
    expect(validateListingImageFileMeta({ type: "image/jpeg", size: 10_485_761 })).toBe(
      "too_large",
    );
  });
});

describe("validateListingImageDimensions", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("flags tiny images as blurry_document", async () => {
    const file = new File([new Uint8Array([1])], "small.jpg", {
      type: "image/jpeg",
    });
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn(async () => ({
        width: 200,
        height: 300,
        close: vi.fn(),
      })),
    );
    await expect(validateListingImageDimensions(file)).resolves.toBe("blurry_document");
  });
});
