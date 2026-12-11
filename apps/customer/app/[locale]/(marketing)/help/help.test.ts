import { describe, expect, it } from "vitest";

import marketingEn from "../../../../../../packages/i18n/messages/en/marketing.json";

import {
  buildSearchIndex,
  getAllArticles,
  getArticleBySlug,
  parseFrontmatter,
  toArticle,
} from "./_lib/content";
import { parseBlocks } from "./_lib/markdown";
import { HELP_CATEGORIES, searchArticles } from "./_lib/search";

describe("help frontmatter", () => {
  it("parses frontmatter keys and body", () => {
    const raw = `---\ntitle: Sample\nsummary: A short summary\ncategory: escrow\nkeywords: one, two, three\norder: 5\n---\n\n## Heading\n\nBody text.`;
    const { data, body } = parseFrontmatter(raw);
    expect(data.title).toBe("Sample");
    expect(data.category).toBe("escrow");
    expect(body.startsWith("## Heading")).toBe(true);
  });

  it("builds an article with parsed keywords and defaults", () => {
    const article = toArticle(
      "sample",
      `---\ntitle: Sample\ncategory: buying\nkeywords: alpha, Beta\n---\nHello.`,
    );
    expect(article.slug).toBe("sample");
    expect(article.category).toBe("buying");
    expect(article.keywords).toEqual(["alpha", "beta"]);
    expect(article.order).toBe(100);
    expect(article.comingSoon).toBe(false);
  });

  it("flags status: coming-soon articles", () => {
    const article = toArticle("later", `---\ntitle: Later\nstatus: coming-soon\n---\nBody.`);
    expect(article.comingSoon).toBe(true);
  });
});

describe("help content collection", () => {
  it("loads roughly twenty articles with valid categories", () => {
    const articles = getAllArticles();
    expect(articles.length).toBeGreaterThanOrEqual(18);
    for (const article of articles) {
      expect(HELP_CATEGORIES).toContain(article.category);
      expect(article.title.length).toBeGreaterThan(0);
      expect(article.summary.length).toBeGreaterThan(0);
    }
  });

  it("ships a real, substantial escrow flagship article", () => {
    const escrow = getArticleBySlug("how-escrow-works");
    expect(escrow).toBeDefined();
    expect(escrow?.category).toBe("escrow");
    // Real content, not a stub.
    expect(escrow?.body.length ?? 0).toBeGreaterThan(1200);
    expect(escrow?.body.toLowerCase()).toContain("held by convergeo");
  });
});

describe("help markdown renderer", () => {
  it("parses headings, lists and paragraphs into blocks", () => {
    const blocks = parseBlocks("## Title\n\nA paragraph.\n\n- one\n- two");
    expect(blocks[0]).toMatchObject({ kind: "heading", level: 2 });
    expect(blocks[1]).toMatchObject({ kind: "p" });
    expect(blocks[2]).toMatchObject({ kind: "ul", items: ["one", "two"] });
  });
});

describe("help FAQ search", () => {
  const index = buildSearchIndex();

  it("returns the escrow article for the query 'escrow'", () => {
    const results = searchArticles(index, "escrow");
    expect(results.length).toBeGreaterThan(0);
    expect(results[0]?.slug).toBe("how-escrow-works");
    expect(results.some((doc) => doc.slug === "how-escrow-works")).toBe(true);
  });

  it("finds delivery help for 'delivery' and refunds for 'refund'", () => {
    expect(searchArticles(index, "delivery").length).toBeGreaterThan(0);
    expect(searchArticles(index, "refund").some((d) => d.category === "returns")).toBe(true);
  });

  it("returns the full index for an empty query and nothing for gibberish", () => {
    expect(searchArticles(index, "")).toHaveLength(index.length);
    expect(searchArticles(index, "zzzqqxnotarealterm")).toHaveLength(0);
  });
});

describe("payment help copy (live MoMo + escrow)", () => {
  it("does not mark core payment articles as coming soon", () => {
    for (const slug of [
      "how-escrow-works",
      "is-my-money-safe",
      "when-funds-are-released",
      "how-refunds-work",
      "mobile-money-payments",
      "vendor-payouts",
      "payment-methods",
    ]) {
      expect(getArticleBySlug(slug)?.comingSoon, slug).toBe(false);
    }
  });

  it("uses the public Convergeo brand, not legacy Vergeo5 or the legal entity name", () => {
    for (const article of getAllArticles()) {
      const bodySanitized = article.body
        .replace(/vergeo5\.com/gi, "")
        .replace(/support@vergeo5\.com/gi, "");
      expect(bodySanitized, article.slug).not.toMatch(/\bvergeo5\b/i);
      expect(article.body, article.slug).not.toMatch(/Convergeo Online Services/i);
    }
  });

  it("does not offer WhatsApp on help surfaces or in article bodies", () => {
    const helpCopy = JSON.stringify(marketingEn.help);
    expect(helpCopy).not.toMatch(/whatsapp/i);
    for (const article of getAllArticles()) {
      expect(article.body, article.slug).not.toMatch(/whatsapp/i);
    }
  });

  it("names support phone and hours on help CTA copy", () => {
    expect(marketingEn.help.cta.body).toContain("Mon–Sat 08:00–18:00");
    expect(marketingEn.help.cta.phone).toContain("+260761359005");
    expect(marketingEn.help.article.contactHint).toContain("+260761359005");
    expect(marketingEn.help.article.contactHint).toContain("support@vergeo5.com");
  });

  it("states support hours as Mon–Sat 08:00–18:00 in marketing contact copy", () => {
    expect(marketingEn.contact.hours.body).toContain("Mon–Sat 08:00–18:00");
    expect(marketingEn.contact.whatsapp.body).toContain("Mon–Sat 08:00–18:00");
  });
});
