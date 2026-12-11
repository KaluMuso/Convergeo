import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import Link from "next/link";
import { createTranslator, NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { getSupportEmail, getSupportPhoneDisplay } from "../contact/_components/config";

import { HelpSearch } from "./_components/help-search";
import { buildSearchIndex } from "./_lib/content";

import type { Metadata } from "next";

import { CustomerRouteShell } from "@/components/customer-route-shell";

type MarketingTranslator = (key: string, values?: Record<string, string | number>) => string;

async function loadMarketing(locale: string): Promise<AbstractIntlMessages> {
  const marketingMessages = await loadNamespace(locale as Locale, "marketing");
  return { marketing: marketingMessages } as AbstractIntlMessages;
}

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
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getMarketingTranslator(locale);
  const title = t("meta.title");
  const description = t("meta.description");
  const canonicalPath = buildLocaleCanonical(locale, "help");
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

export default async function HelpPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getMarketingTranslator(locale);
  const index = buildSearchIndex();
  const clientMessages = await loadMarketing(locale);
  const supportEmail = getSupportEmail();
  const supportPhone = getSupportPhoneDisplay();
  const telHref = supportPhone ? `tel:${supportPhone.replace(/[^+\d]/g, "")}` : null;
  const mailtoHref = `mailto:${supportEmail}`;

  return (
    <main id="marketing-main" className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8">
      <CustomerRouteShell width="content" className="mb-6 max-w-3xl">
        <p className="text-sm font-semibold uppercase tracking-wide text-primary">
          {t("hero.eyebrow")}
        </p>
        <PageHeader title={t("hero.headline")} subtitle={t("hero.subhead")} />
      </CustomerRouteShell>

      <NextIntlClientProvider locale={locale} messages={clientMessages}>
        <HelpSearch index={index} locale={locale} />
      </NextIntlClientProvider>

      <section className="mx-auto mt-6 max-w-3xl space-y-3 rounded-lg border border-border bg-bg-2 p-4 lg:p-5">
        <h2 className="font-display text-h2 text-display-ink">{t("cta.heading")}</h2>
        <p className="text-body text-text-2">{t("cta.body")}</p>
        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
          {telHref ? (
            <a
              className="inline-flex min-h-11 items-center justify-center rounded bg-primary px-4 text-body font-medium text-surface"
              href={telHref}
            >
              {t("cta.phone")}
            </a>
          ) : null}
          <a
            className="inline-flex min-h-11 items-center justify-center rounded border border-border bg-surface px-4 text-body font-medium text-display-ink"
            href={mailtoHref}
          >
            {t("cta.email")}
          </a>
          <LinkButton href={`/${locale}/contact`} variant="secondary" LinkComponent={Link}>
            {t("cta.contact")}
          </LinkButton>
        </div>
      </section>
    </main>
  );
}
