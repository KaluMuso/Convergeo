import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { BookAVisitContact } from "./_components/book-a-visit-contact";

import type { Metadata } from "next";

type MarketingTranslator = (key: string, values?: Record<string, string | number>) => string;

async function getBookAVisitTranslator(locale: string): Promise<MarketingTranslator> {
  const baseMessages = await getMessages();
  const marketingMessages = await loadNamespace(locale as Locale, "marketing");
  const messages = {
    ...baseMessages,
    marketing: marketingMessages,
  } as AbstractIntlMessages;
  return createTranslator({
    locale,
    messages,
    namespace: "marketing.bookAVisit",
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
  const t = await getBookAVisitTranslator(locale);
  return {
    title: t("meta.title"),
    description: t("meta.description"),
    alternates: { canonical: `/${locale}/book-a-visit` },
    robots: { index: true, follow: true },
  };
}

export default async function BookAVisitPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getBookAVisitTranslator(locale);

  const labels = {
    facebook: {
      label: t("methods.facebook.label"),
      hint: t("methods.facebook.hint"),
      external: t("methods.facebook.external"),
    },
    phone: {
      label: t("methods.phone.label"),
      hint: t("methods.phone.hint"),
    },
    email: {
      label: t("methods.email.label"),
      hint: t("methods.email.hint"),
    },
  };

  return (
    <main id="marketing-main" className="mx-auto w-full max-w-md px-4 py-8">
      <header className="mb-8 space-y-3">
        <p className="text-sm font-semibold uppercase tracking-wide text-primary">
          {t("hero.eyebrow")}
        </p>
        <h1 className="font-display text-h1 text-display-ink">{t("hero.headline")}</h1>
        <p className="text-body text-text-2">{t("hero.subhead")}</p>
      </header>

      <section aria-labelledby="book-a-visit-methods-heading" className="space-y-4">
        <h2 id="book-a-visit-methods-heading" className="font-display text-h2 text-display-ink">
          {t("methods.heading")}
        </h2>
        <BookAVisitContact labels={labels} />
      </section>

      <p
        className="mt-8 text-center text-sm font-medium text-text-2"
        data-testid="book-a-visit-schedule"
      >
        {t("scheduleLine")}
      </p>
    </main>
  );
}
