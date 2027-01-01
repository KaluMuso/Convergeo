import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { getSupportEmail } from "../contact/_components/config";

import { getArticleBySlug } from "./_lib/content";

const REPO_ROOT = join(dirname(fileURLToPath(import.meta.url)), "../../../../../../");

function readRepo(relPath: string): string {
  return readFileSync(join(REPO_ROOT, relPath), "utf8");
}

function lineNumberFor(text: string, needle: string): number {
  const idx = text.indexOf(needle);
  if (idx < 0) {
    return -1;
  }
  return text.slice(0, idx).split("\n").length;
}

type ShopGuideEvidenceRow = {
  sentence: string;
  file: string;
  needle: string;
  guideSnippet?: string;
};

/** PR evidence table: each guide sentence and its source proof on master. */
export const SHOP_GUIDE_EVIDENCE: readonly ShopGuideEvidenceRow[] = [
  {
    sentence:
      "During the pilot, selling is by invitation. Book a visit and our team will come to your shop in Lusaka.",
    file: "packages/i18n/messages/en/vendor.json",
    needle:
      "During the pilot, selling is by invitation. Book a visit and our team will come to your shop.",
    guideSnippet:
      "During the pilot, selling is by invitation. [Book a visit](../book-a-visit) and our team will come to your shop in Lusaka",
  },
  {
    sentence: "After the visit, create your seller account in the vendor app",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "After the visit, you create your account",
    guideSnippet: "After the visit, create your seller account",
  },
  {
    sentence: "Joining is free",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Joining is free.",
  },
  {
    sentence: "For now, you can sell products only",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "you can sell **products** only",
    guideSnippet: "you can sell **products** only",
  },
  {
    sentence: "Prohibited: used phones or second-hand clothes (salaula)",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "used phones or second-hand clothes (salaula)",
    guideSnippet: "used phones or second-hand clothes (salaula)",
  },
  {
    sentence: "Prohibited: fresh produce or live animals",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "fresh produce or live animals",
  },
  {
    sentence: "Prohibited: alcohol or medicines",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "alcohol or medicines",
  },
  {
    sentence: "Prohibited: heavy building materials",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "heavy building materials, such as cement and sand",
    guideSnippet: "heavy building materials, such as cement and sand",
  },
  {
    sentence: "Create your seller account",
    file: "packages/i18n/messages/en/auth.json",
    needle: "Create your seller account",
  },
  {
    sentence: "Business or shop name",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Business or shop name",
  },
  {
    sentence: "MTN or Airtel Mobile Money number in your name",
    file: "apps/customer/content/help/vendor-kyc-verification.mdx",
    needle: "MTN or Airtel Mobile Money number in your own name",
    guideSnippet: "MTN or Airtel Mobile Money number in your name",
  },
  {
    sentence: "We reply within 1 working day",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "We reply within 1 working day",
  },
  {
    sentence: "by email and in the app when it is done",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "We will tell you by email and in the app when it is done.",
    guideSnippet: "by email and in the app",
  },
  {
    sentence: "Until your ID is approved, buyers cannot see your products",
    file: "apps/customer/content/help/vendor-kyc-verification.mdx",
    needle: "Buyers cannot see your products until your check is done.",
    guideSnippet: "Until your ID is approved, buyers cannot see your products",
  },
  {
    sentence: "catalogue, payouts, and the vendor dashboard stay locked",
    file: "packages/i18n/messages/en/vendor.json",
    needle:
      "Catalogue, payouts, and the vendor dashboard stay locked until Convergeo verifies your ID and grants seller access.",
  },
  {
    sentence: "up to 8 photos",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Photos (up to 8)",
    guideSnippet: "up to 8",
  },
  {
    sentence: "Weight entered on the listing edit screen (optional)",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Weight of one item (grams)",
    guideSnippet: "edit screen to add weight in grams",
  },
  {
    sentence: "commission before you publish",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "See your commission before you publish.",
    guideSnippet: "commission before you publish",
  },
  {
    sentence: "Catalogue listing goes on sale when you publish",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Your product is on sale!",
    guideSnippet: "goes on sale as soon as you publish",
  },
  {
    sentence: "Search products already here tab label",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Search products already here",
  },
  {
    sentence: "New product path checked before buyers see it",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Our team checks new products before buyers see them.",
    guideSnippet: "our team checks new products before buyers see them",
  },
  {
    sentence: "Commission rate Electronics 5%",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "**Electronics:** 5%",
  },
  {
    sentence: "Commission rate Office and stationery 3%",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "**Office and stationery:** 3%",
  },
  {
    sentence: "You see the rate before you put a product on sale",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "You see the rate before you put a product on sale.",
    guideSnippet: "rate before you put a product on sale",
  },
  {
    sentence: "You pay nothing to join and nothing to list",
    file: "apps/customer/content/help/become-a-vendor.mdx",
    needle: "You pay nothing to join and nothing to list.",
  },
  {
    sentence: "Yes, I have it / I can't do this order",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Yes, I have it",
  },
  {
    sentence: "Start packing",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "Start packing",
  },
  {
    sentence: "14:00 dispatch cut-off",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "before 14:00 (Lusaka time) go out with today's riders.",
    guideSnippet: "before the 14:00 cut-off (Lusaka time)",
  },
  {
    sentence: "ready for the buyer to collect",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "ready for the buyer to collect",
  },
  {
    sentence: "First 5 orders capped at K500",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "First 5 orders capped at K500 each.",
    guideSnippet: "first 5 orders are capped at K500",
  },
  {
    sentence: "48 hours after the order is marked delivered",
    file: "packages/i18n/messages/en/vendor.json",
    needle: "48 hours after the order is marked delivered",
    guideSnippet: "after the order is marked delivered",
  },
  {
    sentence: "K300 Mobile Money payout",
    file: "packages/i18n/messages/en/vendor.json",
    needle:
      "When your balance reaches K300, we send it to your Mobile Money by the next working day, Monday to Saturday.",
  },
  {
    sentence: "transfer fee K8.50",
    file: "apps/customer/content/help/vendor-payouts.mdx",
    needle: "transfer fee (**K8.50**)",
    guideSnippet: "K8.50",
  },
  {
    sentence: "pilot payouts by hand",
    file: "apps/customer/content/help/vendor-payouts.mdx",
    needle: "our team sends payouts by hand",
  },
  {
    sentence: "support email shown via getSupportEmail() on Book a visit",
    file: "apps/customer/app/[locale]/(marketing)/book-a-visit/_components/book-a-visit-contact.tsx",
    needle: "const email = getSupportEmail();",
    guideSnippet: "Email us using the address on [Book a visit]",
  },
  {
    sentence: "support hours Monday–Saturday 08:00–18:00 CAT",
    file: "packages/i18n/messages/en/marketing.json",
    needle: "Monday to Saturday, 08:00–18:00 (CAT)",
    guideSnippet: "Monday to Saturday, 08:00 to 18:00 (CAT)",
  },
];

const COD_CLAIM = /cash on delivery|cash when your order arrives|\bcod\b/i;

describe("shop onboarding guide (become-a-vendor)", () => {
  const article = getArticleBySlug("become-a-vendor");

  it("loads as a selling-category help article", () => {
    expect(article).toBeDefined();
    expect(article?.category).toBe("selling");
    expect(article?.comingSoon).toBe(false);
  });

  it("uses Mobile Money, not MoMo shorthand", () => {
    const body = article?.body ?? "";
    expect(body.toLowerCase()).not.toMatch(/\bmomo\b/);
    expect(body).toMatch(/Mobile Money/);
  });

  it("does not advertise cash on delivery", () => {
    const text = `${article?.summary ?? ""}\n${article?.body ?? ""}`;
    expect(text).not.toMatch(COD_CLAIM);
  });

  it("points to Book a visit for the shared support mailbox from getSupportEmail()", () => {
    const email = getSupportEmail();
    expect(email).toMatch(/^[^\s@]+@[^\s@]+\.[^\s@]+$/);
    expect(article?.body).toMatch(/book a visit/i);
    const bookAVisitSource = readRepo(
      "apps/customer/app/[locale]/(marketing)/book-a-visit/_components/book-a-visit-contact.tsx",
    );
    expect(bookAVisitSource).toContain("getSupportEmail()");
  });

  it("every evidenced sentence appears in the guide body or summary", () => {
    const combined = `${article?.summary ?? ""}\n${article?.body ?? ""}`.replace(/\*\*/g, "");
    for (const row of SHOP_GUIDE_EVIDENCE) {
      const inGuide = (row.guideSnippet ?? row.needle).replace(/\*\*/g, "");
      expect(combined.toLowerCase(), row.sentence).toContain(
        inGuide.replace(/\.$/, "").toLowerCase(),
      );
    }
  });

  it("every evidence needle exists in its cited repo file", () => {
    for (const row of SHOP_GUIDE_EVIDENCE) {
      const source = readRepo(row.file);
      expect(source, `${row.file} missing: ${row.needle}`).toContain(row.needle);
      const line = lineNumberFor(source, row.needle);
      expect(line, row.file).toBeGreaterThan(0);
    }
  });

  it("stays compact enough for a one- to two-page printout", () => {
    const body = article?.body ?? "";
    expect(body.length).toBeGreaterThan(800);
    expect(body.length).toBeLessThan(4500);
  });
});
