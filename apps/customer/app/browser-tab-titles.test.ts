// @vitest-environment node
import { describe, expect, it } from "vitest";

import marketingEn from "../../../packages/i18n/messages/en/marketing.json";
import notificationsEn from "../../../packages/i18n/messages/en/notifications.json";
import vendorEn from "../../../packages/i18n/messages/en/vendor.json";
import {
  CUSTOMER_APP_NAME,
  customerDocumentTitleRepeatsAppName,
  customerTabTitle,
  resolveCustomerDocumentTitle,
} from "../lib/page-title";

function assertCustomerSegment(segment: string) {
  const text = segment.trim();
  expect(text.length).toBeGreaterThan(0);
  expect(customerDocumentTitleRepeatsAppName(text)).toBe(false);
  expect(resolveCustomerDocumentTitle(text)).toBe(`${text} | ${CUSTOMER_APP_NAME}`);
}

describe("customer browser tab titles", () => {
  it("strips legacy — Convergeo suffixes before the layout template runs", () => {
    expect(customerTabTitle("Book a visit — Convergeo")).toBe("Book a visit");
    expect(customerDocumentTitleRepeatsAppName(customerTabTitle("Book a visit — Convergeo"))).toBe(
      false,
    );
  });

  it("uses visible headings for marketing screens instead of meta labels that repeat Convergeo", () => {
    assertCustomerSegment(marketingEn.about.hero.headline);
    assertCustomerSegment(marketingEn.bookAVisit.hero.headline);
    assertCustomerSegment(marketingEn.verify.hero.headline);
    assertCustomerSegment(marketingEn.contact.hero.headline);
    assertCustomerSegment(marketingEn.beta.hero.headline);
    assertCustomerSegment(
      `${vendorEn.pitch.hero.headline} ${vendorEn.pitch.hero.headlineEmphasis}`.trim(),
    );
    assertCustomerSegment(notificationsEn.center.title);

    expect(customerDocumentTitleRepeatsAppName(marketingEn.about.meta.title)).toBe(true);
    expect(customerDocumentTitleRepeatsAppName(marketingEn.bookAVisit.meta.title)).toBe(true);
  });
});
