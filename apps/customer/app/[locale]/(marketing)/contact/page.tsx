import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { MARKETING_MAIN_SHELL_CLASS } from "../../../../lib/marketing-main-shell";
import { customerSeoDocumentTitle } from "../../../../lib/page-title";

import {
  buildWhatsappLink,
  getSupportPhoneDisplay,
  getSupportPhoneTelHref,
  getSupportWhatsappNumber,
} from "./_components/config";
import { ContactForm, type ContactFormLabels } from "./_components/contact-form";
import { SupportChannelLinks } from "./_components/support-channel-links";

import type { Metadata } from "next";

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
    namespace: "marketing.contact",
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
  const supportChannels = Boolean(getSupportWhatsappNumber());
  return {
    title: customerSeoDocumentTitle(t("meta.title")),
    description: supportChannels ? t("meta.description") : t("meta.descriptionNoPhone"),
    alternates: { canonical: `/${locale}/contact` },
  };
}

function buildLabels(t: MarketingTranslator): ContactFormLabels {
  return {
    nameLabel: t("form.nameLabel"),
    namePlaceholder: t("form.namePlaceholder"),
    contactLabel: t("form.phoneLabel"),
    contactPlaceholder: t("form.phonePlaceholder"),
    messageLabel: t("form.messageLabel"),
    messagePlaceholder: t("form.messagePlaceholder"),
    requiredMarker: t("form.requiredMarker"),
    submit: t("form.submit"),
    submitting: t("form.submitting"),
    success: t("form.success"),
    errorGeneric: t("form.errorGeneric"),
    errorRateLimited: t("form.errorRateLimited"),
    errorUnavailable: t("form.errorUnavailable"),
    validation: {
      nameRequired: t("form.validation.nameRequired"),
      nameTooLong: t("form.validation.nameTooLong"),
      messageRequired: t("form.validation.messageRequired"),
      messageTooShort: t("form.validation.messageTooShort"),
      messageTooLong: t("form.validation.messageTooLong"),
      contactTooLong: t("form.validation.contactTooLong"),
      contactRequired: t("form.validation.contactRequired"),
      contactInvalid: t("form.validation.contactInvalid"),
    },
  };
}

export default async function ContactPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getMarketingTranslator(locale);
  const phoneHref = getSupportPhoneTelHref();
  const phoneDisplay = getSupportPhoneDisplay();
  const whatsappHref = buildWhatsappLink();
  const supportChannels = Boolean(getSupportWhatsappNumber());

  return (
    <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} max-w-6xl`}>
      <header className="mx-auto mb-6 max-w-3xl space-y-3">
        <p className="text-sm font-semibold uppercase tracking-wide text-primary">
          {t("hero.eyebrow")}
        </p>
        <h1 className="font-display text-h1 text-display-ink">{t("hero.headline")}</h1>
        <p className="text-body text-text-2">
          {supportChannels ? t("hero.subhead") : t("hero.subheadNoPhone")}
        </p>
      </header>

      <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {supportChannels ? (
          <section className="space-y-3 rounded-lg border border-border bg-bg-2 p-4 lg:p-5">
            <h2 className="font-display text-h2 text-display-ink">{t("call.heading")}</h2>
            <p className="text-body text-text">{t("call.body")}</p>
            <SupportChannelLinks
              phoneHref={phoneHref}
              phoneLabel={phoneDisplay ? t("call.cta", { phone: phoneDisplay }) : null}
              whatsappHref={whatsappHref}
              whatsappLabel={t("call.whatsappCta")}
              testIdPrefix="contact"
            />
            <p className="text-sm text-text-2">{t("call.hint")}</p>
          </section>
        ) : null}

        <section className="space-y-2 rounded-lg border border-border bg-surface p-4 lg:p-5">
          <h2 className="font-display text-h3 text-display-ink">{t("hours.heading")}</h2>
          <p className="text-body text-text-2">{t("hours.body")}</p>
        </section>
      </div>

      <section className="mx-auto max-w-2xl space-y-4">
        <h2 className="font-display text-h2 text-display-ink">{t("form.heading")}</h2>
        <ContactForm labels={buildLabels(t)} />
      </section>
    </main>
  );
}
