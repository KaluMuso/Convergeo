import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { PageHeader } from "@vergeo/ui/src/page-header";
import { buildLocaleCanonical } from "@vergeo/ui/src/seo/json-ld";
import { buildSocialMetadata } from "@vergeo/ui/src/seo/metadata";
import Link from "next/link";
import { createTranslator, NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { MARKETING_MAIN_SHELL_CLASS } from "../../../../lib/marketing-main-shell";
import { readPublicFeatureFlag } from "../../../../lib/shops-pilot-display";
import { getStorefrontAvailability } from "../../../../lib/storefront-availability";
import {
  buildWhatsappLink,
  getSupportPhoneDisplay,
  getSupportPhoneTelHref,
  getSupportWhatsappNumber,
} from "../contact/_components/config";
import { SupportChannelLinks } from "../contact/_components/support-channel-links";

import { HelpSearch } from "./_components/help-search";
import {
  buildSearchIndex,
  getAllArticles,
  isHelpArticleVisible,
  PAY_AT_DOOR_FLAG,
  resolveArticle,
} from "./_lib/content";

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
  const [storefront, payAtDoor] = await Promise.all([
    getStorefrontAvailability(),
    readPublicFeatureFlag(PAY_AT_DOOR_FLAG),
  ]);
  const availability = { ...storefront, payAtDoor };
  // Pilot gates: hide event ticket articles while events_live is off, and cash-on-delivery
  // claims while pay_at_door is off (fail closed).
  const index = buildSearchIndex(
    getAllArticles()
      .filter((article) => isHelpArticleVisible(article, availability))
      .map((article) => resolveArticle(article, payAtDoor)),
  );
  const clientMessages = await loadMarketing(locale);
  const phoneHref = getSupportPhoneTelHref();
  const phoneDisplay = getSupportPhoneDisplay();
  const whatsappHref = buildWhatsappLink();
  const supportChannels = Boolean(getSupportWhatsappNumber());

  return (
    <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} max-w-6xl`}>
      <CustomerRouteShell width="content" className="mb-6 max-w-3xl">
        <p className="text-sm font-semibold uppercase tracking-wide text-primary">
          {t("hero.eyebrow")}
        </p>
        <PageHeader
          title={t("hero.headline")}
          subtitle={supportChannels ? t("hero.subhead") : t("hero.subheadNoPhone")}
        />
      </CustomerRouteShell>

      <NextIntlClientProvider locale={locale} messages={clientMessages}>
        <HelpSearch index={index} locale={locale} supportChannels={supportChannels} />
      </NextIntlClientProvider>

      <section className="mx-auto mt-6 max-w-3xl space-y-3 rounded-lg border border-border bg-bg-2 p-4 lg:p-5">
        <h2 className="font-display text-h2 text-display-ink">{t("cta.heading")}</h2>
        <p className="text-body text-text-2">
          {supportChannels ? t("cta.body") : t("cta.bodyNoPhone")}
        </p>
        <div className="flex flex-col gap-3">
          <LinkButton href={`/${locale}/contact`} variant="secondary" LinkComponent={Link}>
            {t("cta.contact")}
          </LinkButton>
          <SupportChannelLinks
            phoneHref={phoneHref}
            phoneLabel={phoneDisplay ? t("cta.phone", { phone: phoneDisplay }) : null}
            whatsappHref={whatsappHref}
            whatsappLabel={t("cta.whatsapp")}
            phoneVariant="secondary"
            whatsappVariant="secondary"
            testIdPrefix="help-cta"
          />
        </div>
      </section>
    </main>
  );
}
