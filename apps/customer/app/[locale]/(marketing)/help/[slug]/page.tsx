import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { buildLocaleCanonical, JsonLdScript } from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { getSupportEmail } from "../../contact/_components/config";
import { MARKETING_MAIN_SHELL_CLASS } from "../../../../../lib/marketing-main-shell";
import { readPublicFeatureFlag } from "../../../../../lib/shops-pilot-display";
import { getStorefrontAvailability } from "../../../../../lib/storefront-availability";
import {
  getArticleBySlug,
  getArticleSlugs,
  getRelatedArticles,
  isHelpArticleVisible,
  PAY_AT_DOOR_FLAG,
  resolveArticle,
} from "../_lib/content";
import { Markdown } from "../_lib/markdown";

import type { Metadata } from "next";

export const dynamicParams = false;

type MarketingTranslator = (key: string, values?: Record<string, string | number>) => string;

async function getMarketingTranslator(locale: string): Promise<MarketingTranslator> {
  const baseMessages = await getMessages();
  const marketingMessages = await loadNamespace(locale as Locale, "marketing");
  const messages = {
    ...baseMessages,
    marketing: marketingMessages,
  } as AbstractIntlMessages;
  return createTranslator({
    locale,
    messages,
    namespace: "marketing.help",
  }) as unknown as MarketingTranslator;
}

type PageProps = {
  params: Promise<{ locale: string; slug: string }>;
};

export function generateStaticParams() {
  return LOCALES.flatMap((locale) => getArticleSlugs().map((slug) => ({ locale, slug })));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale, slug } = await params;
  const article = getArticleBySlug(slug);
  if (!article) {
    return {};
  }
  const title = article.title;
  const description = article.summary;
  const canonicalPath = buildLocaleCanonical(locale, "help", slug);
  return {
    title,
    description,
    alternates: { canonical: canonicalPath },
    ...buildSocialMetadata({
      title,
      description,
      locale,
      url: canonicalPath,
    }),
  };
}

export default async function HelpArticlePage({ params }: PageProps) {
  const { locale, slug } = await params;
  setRequestLocale(locale);
  const rawArticle = getArticleBySlug(slug);
  const [storefront, payAtDoor] = await Promise.all([
    getStorefrontAvailability(),
    readPublicFeatureFlag(PAY_AT_DOOR_FLAG),
  ]);
  const availability = { ...storefront, payAtDoor };
  if (!rawArticle || !isHelpArticleVisible(rawArticle, availability)) {
    notFound();
  }
  const article = resolveArticle(rawArticle, payAtDoor);

  const t = await getMarketingTranslator(locale);
  const related = getRelatedArticles(article).filter((other) =>
    isHelpArticleVisible(other, availability),
  );

  const articleSchema = {
    "@context": "https://schema.org",
    "@type": "Article",
    headline: article.title,
    description: article.summary,
    articleSection: t(`categories.${article.category}`),
  };

  return (
    <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} max-w-6xl`}>
      <div className="mx-auto max-w-3xl">
        <JsonLdScript data={articleSchema} />

        <nav className="mb-6">
          <Link
            className="inline-flex min-h-11 items-center rounded px-1 text-sm text-primary underline-offset-2 hover:underline focus-visible:shadow-focusRing focus-visible:outline-none"
            href={`/${locale}/help`}
          >
            {t("article.backToHelp")}
          </Link>
        </nav>

        <header className="mb-6 space-y-2">
          <p className="text-sm font-semibold uppercase tracking-wide text-primary">
            {t("article.inCategory", {
              category: t(`categories.${article.category}`),
            })}
          </p>
          <h1 className="font-display text-h1 text-display-ink">{article.title}</h1>
        </header>

        {article.comingSoon ? (
          <p
            role="note"
            data-testid="help-coming-soon-notice"
            className="mb-6 rounded-lg border border-border bg-primary-tint p-4 text-sm font-medium text-primary-deep"
          >
            {t("article.comingSoon")}
          </p>
        ) : null}

        <article className="mb-6 space-y-4">
          <Markdown content={article.body} />
          {article.orderMessages ? (
            <p className="text-sm text-muted" data-testid="help-order-message-support">
              {t("article.orderMessageSupport", { email: getSupportEmail() })}
            </p>
          ) : null}
        </article>

        {related.length > 0 ? (
          <section className="mb-6 space-y-3">
            <h2 className="font-display text-h3 text-display-ink">{t("article.relatedHeading")}</h2>
            <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {related.map((item) => (
                <li key={item.slug}>
                  <Link
                    className="flex min-h-11 w-full items-center rounded px-1 text-primary underline-offset-2 hover:underline focus-visible:shadow-focusRing focus-visible:outline-none"
                    href={`/${locale}/help/${item.slug}`}
                  >
                    {item.title}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        <section className="space-y-3 rounded-lg border border-border bg-bg-2 p-4 lg:p-5">
          <h2 className="font-display text-h3 text-display-ink">{t("article.notHelpful")}</h2>
          <LinkButton href={`/${locale}/contact`} variant="primary" LinkComponent={Link}>
            {t("article.contactCta")}
          </LinkButton>
        </section>
      </div>
    </main>
  );
}
