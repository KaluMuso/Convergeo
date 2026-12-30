import { describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { generateMetadata } from "./page";

const ORDER_UUID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

describe("vendor order detail metadata", () => {
  it("uses the page heading without order codes or a doubled app name", async () => {
    const meta = await generateMetadata({
      params: Promise.resolve({ locale: "en", id: ORDER_UUID }),
    });
    const expected = (vendorMessages.orders as { meta: { title: string } }).meta.title.replace(
      /\s+[—–-]\s+Convergeo(?:\s+(?:Vendor|Seller|Admin))?\s*$/u,
      "",
    );
    expect(meta.title).toBe(expected);
    expect(String(meta.title)).not.toContain(ORDER_UUID);
    expect(String(meta.title)).not.toMatch(/\bConvergeo\b/i);
  });
});
