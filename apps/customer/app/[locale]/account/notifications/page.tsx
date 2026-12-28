import { LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, NextIntlClientProvider } from "next-intl";
import { setRequestLocale } from "next-intl/server";

import { notificationClientMessages } from "../../_components/notification-bell-island";

import { CustomerNotificationsPage } from "./notifications-client";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return { robots: { index: false, follow: false } };
  }
  const messages = await notificationClientMessages(locale);
  const t = createTranslator({ locale, messages, namespace: "notifications" });
  return { title: t("center.title"), robots: { index: false, follow: false } };
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountNotificationsPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  setRequestLocale(locale);
  const messages = await notificationClientMessages(locale);
  const t = createTranslator({ locale, messages, namespace: "notifications" });

  return (
    <section
      aria-labelledby="notifications-heading"
      className="mt-6 flex w-full max-w-full flex-col gap-4 overflow-x-clip"
    >
      <div>
        <h2 id="notifications-heading" className="font-display text-h2 text-display-ink">
          {t("center.title")}
        </h2>
        <p className="mt-1 text-sm text-text-2">{t("center.pageDescription")}</p>
      </div>
      <NextIntlClientProvider locale={locale} messages={messages}>
        <CustomerNotificationsPage locale={locale} />
      </NextIntlClientProvider>
    </section>
  );
}
