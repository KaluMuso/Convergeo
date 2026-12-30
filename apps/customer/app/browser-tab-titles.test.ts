// @vitest-environment node
import { loadNamespace, LOCALES } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

import marketingEn from "../../../packages/i18n/messages/en/marketing.json";
import notificationsEn from "../../../packages/i18n/messages/en/notifications.json";
import vendorEn from "../../../packages/i18n/messages/en/vendor.json";
import {
  CUSTOMER_APP_NAME,
  customerAbsoluteTitleRepeatsAppName,
  customerDocumentTitleRepeatsAppName,
  customerSeoDocumentTitle,
  customerTabTitle,
  resolveCustomerDocumentTitle,
} from "../lib/page-title";

function assertCustomerSeoMetaTitle(metaTitle: string) {
  const text = metaTitle.trim();
  expect(text.length).toBeGreaterThan(0);
  expect(customerAbsoluteTitleRepeatsAppName(text)).toBe(false);
  const absolute = customerSeoDocumentTitle(text);
  expect(absolute).toEqual({ absolute: text });
  expect(customerDocumentTitleRepeatsAppName(text)).toBe(true);
}

describe("customer browser tab titles", () => {
  it("strips legacy — Convergeo suffixes before the layout template runs", () => {
    expect(customerTabTitle("Book a visit — Convergeo")).toBe("Book a visit");
    expect(customerDocumentTitleRepeatsAppName(customerTabTitle("Book a visit — Convergeo"))).toBe(
      false,
    );
  });

  it("uses master meta.title SEO copy for marketing screens (absolute, no doubled layout suffix)", () => {
    assertCustomerSeoMetaTitle(marketingEn.about.meta.title);
    assertCustomerSeoMetaTitle(marketingEn.bookAVisit.meta.title);
    assertCustomerSeoMetaTitle(marketingEn.verify.meta.title);
    assertCustomerSeoMetaTitle(marketingEn.contact.meta.title);
    assertCustomerSeoMetaTitle(marketingEn.beta.meta.title);
    assertCustomerSeoMetaTitle(vendorEn.pitch.meta.title);

    expect(resolveCustomerDocumentTitle(notificationsEn.center.title)).toBe(
      `${notificationsEn.center.title} | ${CUSTOMER_APP_NAME}`,
    );
    expect(customerDocumentTitleRepeatsAppName(notificationsEn.center.title)).toBe(false);
  });

  it("keeps marketing meta titles non-empty and non-duplicated in every shipped locale", async () => {
    const marketingKeys = ["about", "bookAVisit", "verify", "contact", "beta"] as const;

    for (const locale of LOCALES) {
      const marketing = (await loadNamespace(locale, "marketing")) as typeof marketingEn;
      const vendor = (await loadNamespace(locale, "vendor")) as typeof vendorEn;

      for (const key of marketingKeys) {
        const metaTitle = marketing[key].meta.title;
        expect(metaTitle.trim().length, `${locale}/${key}`).toBeGreaterThan(0);
        expect(customerAbsoluteTitleRepeatsAppName(metaTitle), `${locale}/${key}`).toBe(false);
      }

      const sellTitle = vendor.pitch.meta.title;
      expect(sellTitle.trim().length, `${locale}/sell`).toBeGreaterThan(0);
      expect(customerAbsoluteTitleRepeatsAppName(sellTitle), `${locale}/sell`).toBe(false);
    }
  });
});
