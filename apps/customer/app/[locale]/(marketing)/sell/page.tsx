import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { JsonLdScript } from "@vergeo/ui/src/seo/json-ld";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { MARKETING_MAIN_SHELL_CLASS } from "../../../../lib/marketing-main-shell";
import { customerSeoDocumentTitle } from "../../../../lib/page-title";
import { defaultSocialImages } from "../../../../lib/seo/social-image";
import { readPublicFeatureFlag } from "../../../../lib/shops-pilot-display";
import { getStorefrontAvailability } from "../../../../lib/storefront-availability";

import { fetchCommissionRates } from "./_components/commission-rates";
import { CommissionTable } from "./_components/commission-table";
import { Cta } from "./_components/cta";
import { Faq, FAQ_KEYS, faqAnswerKey } from "./_components/faq";
import { Hero } from "./_components/hero";
import { HowItWorks } from "./_components/how-it-works";
import { KycExplainer } from "./_components/kyc-explainer";
import { PayoutPromise } from "./_components/payout-promise";
import { type SellLive } from "./_components/sell-live";

import type { Metadata } from "next";

type PitchTranslator = {
  (key: string, values?: Record<string, string | number>): string;
};

async function getPitchTranslator(locale: string): Promise<PitchTranslator> {
  const baseMessages = await getMessages();
  const vendorMessages = await loadNamespace(locale as Locale, "vendor");
  const messages = { ...baseMessages, vendor: vendorMessages } as AbstractIntlMessages;

  return createTranslator({
    locale,
    messages,
    namespace: "vendor.pitch",
  }) as unknown as PitchTranslator;
}

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const t = await getPitchTranslator(locale);

  return {
    title: customerSeoDocumentTitle(t("meta.title")),
    description: t("meta.description"),
    alternates: {
      canonical: `/${locale}/sell`,
    },
    openGraph: {
      title: t("meta.title"),
      description: t("meta.description"),
      type: "website",
      locale,
      url: `/${locale}/sell`,
      images: defaultSocialImages(locale),
    },
    robots: {
      index: true,
      follow: true,
    },
  };
}

function buildFaqSchema(t: PitchTranslator, live: SellLive) {
  return {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQ_KEYS.map((key) => ({
      "@type": "Question",
      name: t(`faq.items.${key}.question`),
      acceptedAnswer: {
        "@type": "Answer",
        text: t(faqAnswerKey(key, live)),
      },
    })),
  };
}

export default async function SellPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getPitchTranslator(locale);
  const commissionRates = await fetchCommissionRates();
  // Fail closed: a missing flag row or read error counts as OFF (no cash claim).
  const payAtDoor = await readPublicFeatureFlag("pay_at_door");
  const [availability, supplies] = await Promise.all([
    getStorefrontAvailability(),
    readPublicFeatureFlag("business_buyers"),
  ]);
  const live: SellLive = { ...availability, supplies };
  const faqSchema = buildFaqSchema(t, live);

  return (
    <>
      <JsonLdScript data={faqSchema} />
      <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} overflow-x-hidden`}>
        <Hero locale={locale} t={t} live={live} />
        <CommissionTable locale={locale} rates={commissionRates} t={t} live={live} />
        <HowItWorks t={t} />
        <KycExplainer t={t} live={live} />
        <PayoutPromise t={t} payAtDoor={payAtDoor} />
        <Faq t={t} live={live} />
        <Cta locale={locale} t={t} />
      </main>
    </>
  );
}
