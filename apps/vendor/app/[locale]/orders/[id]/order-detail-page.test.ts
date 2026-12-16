import { describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { generateMetadata } from "./page";

const ORDER_UUID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

describe("vendor order detail metadata", () => {
  it("uses the short order code in the document title", async () => {
    const meta = await generateMetadata({
      params: Promise.resolve({ locale: "en", id: ORDER_UUID }),
    });
    const detailTitle = (
      vendorMessages.orders as { meta: { detailTitle: string } }
    ).meta.detailTitle.replace("{code}", "AAAAAAAA");
    expect(meta.title).toBe(detailTitle);
    expect(String(meta.title)).not.toContain(ORDER_UUID);
  });
});
