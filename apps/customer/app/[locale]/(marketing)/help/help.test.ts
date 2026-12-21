import { Fragment, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  buildSearchIndex,
  getAllArticles,
  getArticleBySlug,
  parseFrontmatter,
  toArticle,
} from "./_lib/content";
import { parseBlocks, renderInline } from "./_lib/markdown";
import { HELP_CATEGORIES, searchArticles } from "./_lib/search";

function inlineHtml(text: string): string {
  return renderToStaticMarkup(createElement(Fragment, null, ...renderInline(text)));
}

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
    expect(searchArticles(index, "delivery").some((d) => d.category === "delivery")).toBe(true);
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
      expect(article.body, article.slug).not.toMatch(/vergeo5/i);
      expect(article.body, article.slug).not.toMatch(/Convergeo Online Services/i);
    }
  });

  it("help CTA offers no WhatsApp while WhatsApp is not live", async () => {
    const { default: marketing } =
      await import("../../../../../../packages/i18n/messages/en/marketing.json");
    const cta = (marketing as { help: { cta: Record<string, string> } }).help.cta;
    expect(cta.whatsapp).toBeUndefined();
    expect(cta.phone).toContain("+260761359005");
  });
});

describe("help markdown wrapped list items", () => {
  it("joins an indented continuation line into the list item so bold spans render", () => {
    const blocks = parseBlocks(
      "- **After:** recover them from the\n  vendor's **next payouts**.\n- two",
    );
    expect(blocks).toEqual([
      {
        kind: "ul",
        items: ["**After:** recover them from the vendor's **next payouts**.", "two"],
      },
    ]);
  });

  it("renders a wrapped bold list item without leaving the closer open", () => {
    const blocks = parseBlocks(
      "- **After funds are released:** we still honour valid refunds and **recover them from the\n  vendor's next payouts**.",
    );
    const item = (blocks[0] as { kind: "ul"; items: string[] }).items[0] ?? "";
    const html = inlineHtml(item);
    expect(html).toContain("<strong>After funds are released:</strong>");
    expect(html).toContain("<strong>recover them from the vendor&#x27;s next payouts</strong>");
    expect(html).not.toContain("<strong>next payouts");
    expect(html).not.toContain("**");
  });

  it("closes bold before punctuation even when another bold phrase follows", () => {
    const html = inlineHtml(
      "Change-of-mind returns are **optional per listing**. Where a vendor allows them, the listing shows a return window (usually **48 hours to 7 days**).",
    );
    expect(html).toContain("<strong>optional per listing</strong>");
    expect(html).toContain(". Where a vendor allows them");
    expect(html).not.toContain("<strong>. Where a vendor allows them");
    expect(html).toContain("<strong>48 hours to 7 days</strong>");
    expect(html).not.toContain("**");
  });

  it("renders bold in a paragraph joined across line wraps", () => {
    const blocks = parseBlocks(
      "Payment is **held by Convergeo through our licensed payment provider, Lenco**, and is **not paid to the\nvendor** until delivery.",
    );
    const paragraph = (blocks[0] as { kind: "p"; text: string }).text;
    const html = inlineHtml(paragraph);
    expect(html).toContain(
      "<strong>held by Convergeo through our licensed payment provider, Lenco</strong>",
    );
    expect(html).toContain("<strong>not paid to the vendor</strong>");
    expect(html).not.toContain("**");
  });

  it("leaves no raw ** in rendered article body text", () => {
    for (const article of getAllArticles()) {
      const rendered = parseBlocks(article.body)
        .map((block) => {
          if (block.kind === "ul" || block.kind === "ol") {
            return block.items.map((item) => inlineHtml(item)).join("\n");
          }
          if ("text" in block) {
            return inlineHtml(block.text);
          }
          return "";
        })
        .join("\n");
      expect(rendered, article.slug).not.toContain("**");
    }
  });

  it("leaves no unbalanced bold markers in any article body", () => {
    for (const article of getAllArticles()) {
      const text = parseBlocks(article.body)
        .map((block) =>
          block.kind === "ul" || block.kind === "ol"
            ? block.items.join("\n")
            : "text" in block
              ? block.text
              : "",
        )
        .join("\n");
      const markers = (text.match(/\*\*/g) ?? []).length;
      expect(markers % 2, `${article.slug} has unbalanced ** markers`).toBe(0);
    }
  });
});

describe("help pilot visibility", () => {
  it("hides event articles while events_live is off", async () => {
    const { isHelpArticleVisible } = await import("./_lib/content");
    expect(isHelpArticleVisible({ category: "events" }, { events: false })).toBe(false);
    expect(isHelpArticleVisible({ category: "events" }, { events: true })).toBe(true);
    expect(isHelpArticleVisible({ category: "buying" }, { events: false })).toBe(true);
  });
});
