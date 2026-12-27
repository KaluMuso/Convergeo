import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { isHelpCategory, type HelpCategory, type HelpSearchDoc } from "./search";

export { HELP_CATEGORIES, type HelpCategory, type HelpSearchDoc } from "./search";

export type HelpArticle = {
  slug: string;
  title: string;
  summary: string;
  category: HelpCategory;
  keywords: string[];
  order: number;
  /** True for articles describing features that are not live during the pilot. */
  comingSoon: boolean;
  /** Feature flag that must be ON for the whole article to be listed (e.g. `pay_at_door`). */
  flag: string | null;
  /** Alternate summary/keywords used only when `pay_at_door` is ON (see `resolveArticle`). */
  summaryWithCod: string | null;
  keywordsWithCod: string[] | null;
  body: string;
};

export const PAY_AT_DOOR_FLAG = "pay_at_door";
export const TICKET_SENDING_FLAG = "event_ticket_sending_live";

// Webpack bakes `import.meta.url` to the BUILD machine's source path (/vercel/build/...),
// which does not exist in the deployed serverless function, so also try paths relative to
// the function's working directory (the files are shipped via `outputFileTracingIncludes`
// in next.config.ts). The module-relative path still serves vitest and local builds.
const CONTENT_DIR_CANDIDATES = [
  join(dirname(fileURLToPath(import.meta.url)), "../../../../../content/help"),
  join(process.cwd(), "content/help"),
  join(process.cwd(), "apps/customer/content/help"),
];

function resolveContentDir(): string {
  return CONTENT_DIR_CANDIDATES.find((dir) => existsSync(dir)) ?? CONTENT_DIR_CANDIDATES[0]!;
}

/**
 * Parse a tiny YAML-ish frontmatter block delimited by `---`.
 * Supports `key: value` scalars and comma-separated `keywords`.
 */
export function parseFrontmatter(raw: string): {
  data: Record<string, string>;
  body: string;
} {
  const normalised = raw.replace(/\r\n/g, "\n");
  const match = /^---\n([\s\S]*?)\n---\n?([\s\S]*)$/.exec(normalised);
  if (!match) {
    return { data: {}, body: normalised.trim() };
  }

  const frontmatter = match[1] ?? "";
  const rest = match[2] ?? "";
  const data: Record<string, string> = {};
  for (const line of frontmatter.split("\n")) {
    const colon = line.indexOf(":");
    if (colon === -1) {
      continue;
    }
    const key = line.slice(0, colon).trim();
    let value = line.slice(colon + 1).trim();
    if (
      (value.startsWith('"') && value.endsWith('"')) ||
      (value.startsWith("'") && value.endsWith("'"))
    ) {
      value = value.slice(1, -1);
    }
    if (key) {
      data[key] = value;
    }
  }

  return { data, body: rest.trim() };
}

export function toArticle(slug: string, raw: string): HelpArticle {
  const { data, body } = parseFrontmatter(raw);
  const category = isHelpCategory(data.category ?? "") ? (data.category as HelpCategory) : "buying";
  const keywords = (data.keywords ?? "")
    .split(",")
    .map((keyword) => keyword.trim().toLowerCase())
    .filter((keyword) => keyword.length > 0);

  const splitKeywords = (value: string): string[] =>
    value
      .split(",")
      .map((keyword) => keyword.trim().toLowerCase())
      .filter((keyword) => keyword.length > 0);

  return {
    slug,
    title: data.title ?? slug,
    summary: data.summary ?? "",
    category,
    keywords,
    order: Number.parseInt(data.order ?? "100", 10) || 100,
    comingSoon: data.status === "coming-soon",
    flag: data.flag ? data.flag : null,
    summaryWithCod: data.summary_pay_at_door ? data.summary_pay_at_door : null,
    keywordsWithCod: data.keywords_pay_at_door ? splitKeywords(data.keywords_pay_at_door) : null,
    body,
  };
}

let cache: HelpArticle[] | undefined;

export function getAllArticles(): HelpArticle[] {
  if (cache) {
    return cache;
  }

  const contentDir = resolveContentDir();
  const files = readdirSync(contentDir).filter((file) => file.endsWith(".mdx"));
  const articles = files.map((file) => {
    const slug = file.replace(/\.mdx$/, "");
    return toArticle(slug, readFileSync(`${contentDir}/${file}`, "utf8"));
  });

  articles.sort((a, b) => a.order - b.order || a.title.localeCompare(b.title));
  cache = articles;
  return articles;
}

/**
 * Pilot gates: event ticket articles are hidden while `events_live` is off, and any
 * article with `flag: pay_at_door` or `flag: event_ticket_sending_live` is hidden while
 * that switch is off. A missing reading means OFF (fail closed).
 */
export function isHelpArticleVisible(
  article: Pick<HelpArticle, "category"> & { flag?: string | null },
  availability: { events: boolean; payAtDoor?: boolean; ticketSending?: boolean },
): boolean {
  if (article.flag === TICKET_SENDING_FLAG && availability.ticketSending !== true) {
    return false;
  }
  if (article.flag === PAY_AT_DOOR_FLAG && availability.payAtDoor !== true) {
    return false;
  }
  return article.category !== "events" || availability.events;
}

const IF_RE = /^<!--\s*if:pay_at_door\s*-->$/;
const ELSE_RE = /^<!--\s*else\s*-->$/;
const ENDIF_RE = /^<!--\s*endif\s*-->$/;

/**
 * Resolve `<!-- if:pay_at_door --> … <!-- else --> … <!-- endif -->` line blocks.
 * Marker lines never reach the renderer. With the flag OFF only the `else` branch
 * (or nothing) survives, so cash-on-delivery claims are absent; ON restores them.
 */
export function resolvePayAtDoorBlocks(body: string, payAtDoor: boolean): string {
  const out: string[] = [];
  let state: "none" | "if" | "else" = "none";
  for (const line of body.split("\n")) {
    const marker = line.trim();
    if (IF_RE.test(marker)) {
      state = "if";
    } else if (state === "if" && ELSE_RE.test(marker)) {
      state = "else";
    } else if (state !== "none" && ENDIF_RE.test(marker)) {
      state = "none";
    } else if (
      state === "none" ||
      (state === "if" && payAtDoor) ||
      (state === "else" && !payAtDoor)
    ) {
      out.push(line);
    }
  }
  return out
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** Article as shown to buyers for the current `pay_at_door` reading. */
export function resolveArticle(article: HelpArticle, payAtDoor: boolean): HelpArticle {
  return {
    ...article,
    summary: payAtDoor && article.summaryWithCod ? article.summaryWithCod : article.summary,
    keywords: payAtDoor && article.keywordsWithCod ? article.keywordsWithCod : article.keywords,
    body: resolvePayAtDoorBlocks(article.body, payAtDoor),
  };
}

export function getArticleSlugs(): string[] {
  return getAllArticles().map((article) => article.slug);
}

export function getArticleBySlug(slug: string): HelpArticle | undefined {
  return getAllArticles().find((article) => article.slug === slug);
}

export function getRelatedArticles(article: HelpArticle, limit = 3): HelpArticle[] {
  return getAllArticles()
    .filter((other) => other.slug !== article.slug && other.category === article.category)
    .slice(0, limit);
}

export function toSearchDoc(article: HelpArticle): HelpSearchDoc {
  return {
    slug: article.slug,
    title: article.title,
    summary: article.summary,
    category: article.category,
    keywords: article.keywords,
  };
}

export function buildSearchIndex(articles: HelpArticle[] = getAllArticles()): HelpSearchDoc[] {
  return articles.map(toSearchDoc);
}
