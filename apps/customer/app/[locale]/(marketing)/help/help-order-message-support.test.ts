import { describe, expect, it, vi } from "vitest";

import { getArticleBySlug, toArticle } from "./_lib/content";

vi.mock("../contact/_components/config", () => ({
  getSupportEmail: () => "support@vergeo5.com",
}));

describe("help order-message support line", () => {
  it("reads orderMessages from frontmatter", () => {
    const article = toArticle("updates", `---\ntitle: X\norderMessages: true\n---\nBody.`);
    expect(article.orderMessages).toBe(true);
  });

  it("flags articles that talk about order update messages", () => {
    for (const slug of [
      "tracking-your-order",
      "how-escrow-works",
      "is-my-money-safe",
      "change-or-cancel-an-order",
      "pickup-with-qr-and-pin",
    ]) {
      expect(getArticleBySlug(slug)?.orderMessages).toBe(true);
    }
  });

  it("exposes the support address via marketing copy placeholder", async () => {
    const { default: messages } =
      await import("../../../../../../packages/i18n/messages/en/marketing.json");
    const line = (messages as { help: { article: { orderMessageSupport: string } } }).help.article
      .orderMessageSupport;
    expect(line).toContain("{email}");
    expect(line.toLowerCase()).toContain("order");
  });
});
