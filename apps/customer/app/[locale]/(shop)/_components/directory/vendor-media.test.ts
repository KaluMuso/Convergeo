import { describe, expect, it } from "vitest";

import { isAllowedVendorMediaUrl } from "./vendor-media";

describe("isAllowedVendorMediaUrl", () => {
  it("allows https Cloudinary hosts only", () => {
    expect(isAllowedVendorMediaUrl("https://res.cloudinary.com/demo/image/upload/logo.png")).toBe(
      true,
    );
    expect(isAllowedVendorMediaUrl("http://res.cloudinary.com/demo/logo.png")).toBe(false);
    expect(isAllowedVendorMediaUrl("https://evil.example/logo.png")).toBe(false);
    expect(isAllowedVendorMediaUrl("not-a-url")).toBe(false);
  });
});
