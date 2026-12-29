import { Fragment, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  buildSearchIndex,
  getAllArticles,
  getArticleBySlug,
  isHelpArticleVisible,
  parseFrontmatter,
  resolveArticle,
  toArticle,
} from "./_lib/content";
import { HELP_MARKDOWN_LINK_CLASS, parseBlocks, renderInline } from "./_lib/markdown";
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
  it("gives inline article links a 44px-tall tap target class", () => {
    const html = inlineHtml("See [How escrow works](how-escrow-works).");
    expect(html).toContain("min-h-11");
    expect(HELP_MARKDOWN_LINK_CLASS).toContain("min-h-11");
  });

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

  it("help CTA includes call and WhatsApp labels for pilot support", async () => {
    const { default: marketing } =
      await import("../../../../../../packages/i18n/messages/en/marketing.json");
    const cta = (marketing as { help: { cta: Record<string, string> } }).help.cta;
    expect(cta.whatsapp).toMatch(/whatsapp/i);
    expect(cta.phone).toContain("{phone}");
    expect(JSON.stringify(marketing)).not.toMatch(/761\s?359\s?005/);
    expect(cta.body).toMatch(/whatsapp/i);
    expect(cta.body).not.toMatch(/reply by email/i);
  });

  it("offers contact-form copy when no support phone is configured", async () => {
    const { default: marketing } =
      await import("../../../../../../packages/i18n/messages/en/marketing.json");
    const help = (
      marketing as {
        help: {
          hero: Record<string, string>;
          cta: Record<string, string>;
          search: Record<string, string>;
        };
      }
    ).help;
    const subheadNoPhone = help.hero.subheadNoPhone;
    const bodyNoPhone = help.cta.bodyNoPhone;
    const noResultsHintNoPhone = help.search.noResultsHintNoPhone;
    const placeholder = help.search.placeholder;
    expect(subheadNoPhone).toBeDefined();
    expect(bodyNoPhone).toBeDefined();
    expect(noResultsHintNoPhone).toBeDefined();
    expect(placeholder).toBeDefined();
    expect(subheadNoPhone!.toLowerCase()).toContain("send us a message");
    expect(subheadNoPhone).not.toMatch(/whatsapp/i);
    expect(bodyNoPhone!.toLowerCase()).toContain("send us a message");
    expect(bodyNoPhone).not.toMatch(/whatsapp/i);
    expect(noResultsHintNoPhone!.toLowerCase()).toContain("send us a message");
    expect(placeholder!.length).toBeLessThanOrEqual(24);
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

  it("renders adjacent bold spans in a wrapped list item without raw **", () => {
    const blocks = parseBlocks(
      "- **After funds are released:** we still honour valid refunds and **recover them from the\n  vendor** **next payouts**.",
    );
    const item = (blocks[0] as { kind: "ul"; items: string[] }).items[0] ?? "";
    const html = inlineHtml(item);
    expect(html).toContain("<strong>After funds are released:</strong>");
    expect(html).toContain("<strong>recover them from the vendor</strong>");
    expect(html).toMatch(/<strong>next payouts<\/strong>/);
    expect(html).not.toContain("**");
  });

  it("keeps a closing ** closed when text follows it directly", () => {
    const html = inlineHtml(
      "Returns are **optional per listing**. Where allowed, the window is (usually **48 hours to 7 days**) and the item must be **unused**.",
    );
    expect(html).toContain("<strong>optional per listing</strong>. Where allowed");
    expect(html).toContain("(usually <strong>48 hours to 7 days</strong>) and");
    expect(html.match(/<strong>/g)).toHaveLength(3);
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

describe("help cash-on-delivery gating (pay_at_door)", () => {
  const COD_CLAIM = /cash on delivery|cash when your order arrives|\bcod\b/i;
  const visible = (payAtDoor: boolean) =>
    getAllArticles()
      .filter((article) => isHelpArticleVisible(article, { events: true, payAtDoor }))
      .map((article) => resolveArticle(article, payAtDoor));

  it("lists the cash-on-delivery article only while the flag is ON", () => {
    expect(visible(true).map((a) => a.slug)).toContain("cash-on-delivery");
    expect(visible(false).map((a) => a.slug)).not.toContain("cash-on-delivery");
  });

  it("fails closed when the flag reading is missing", () => {
    const article = getArticleBySlug("cash-on-delivery");
    expect(article).toBeDefined();
    expect(isHelpArticleVisible(article!, { events: true })).toBe(false);
  });

  it("payment-methods loses the cash-on-delivery part while the flag is OFF", () => {
    const off = visible(false).find((a) => a.slug === "payment-methods");
    const on = visible(true).find((a) => a.slug === "payment-methods");
    expect(off).toBeDefined();
    expect(on).toBeDefined();
    expect(off!.body).not.toMatch(COD_CLAIM);
    expect(`${off!.summary} ${off!.keywords.join(" ")}`).not.toMatch(COD_CLAIM);
    expect(off!.body).not.toContain("<!--");
    expect(on!.body).toMatch(/cash on delivery/i);
    expect(on!.summary).toMatch(/cash on delivery/i);
    expect(on!.body).not.toContain("<!--");
  });

  it("no visible article advertises cash on delivery while the flag is OFF", () => {
    for (const article of visible(false)) {
      expect(article.body, article.slug).not.toMatch(COD_CLAIM);
      expect(article.summary, article.slug).not.toMatch(COD_CLAIM);
      expect(article.body, article.slug).not.toContain("<!--");
    }
  });

  it("no visible article mentions paying cash while the flag is OFF", () => {
    for (const article of visible(false)) {
      expect(article.body, article.slug).not.toMatch(
        /cash (orders?|amount|and mobile)|pay(ing)? (the )?cash|cash when/i,
      );
    }
  });

  it("search index built for the OFF state has no cash-on-delivery entry", () => {
    const index = buildSearchIndex(visible(false));
    expect(index.map((doc) => doc.slug)).not.toContain("cash-on-delivery");
    expect(JSON.stringify(index)).not.toMatch(COD_CLAIM);
  });
});
