import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { NextIntlClientProvider } from "next-intl";
import { setRequestLocale } from "next-intl/server";

import { customerClipsEnabled } from "../../../../../lib/customer-clips/flag-server";
import { ShareClipFlow } from "../_components/share-clip-flow";

type PageProps = { params: Promise<{ locale: string }> };

export default async function AccountShareClipPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) return null;
  setRequestLocale(locale);

  if (!(await customerClipsEnabled())) {
    notFound();
  }

  const customerClips = await loadNamespace(locale as Locale, "customerClips");

  return (
    <NextIntlClientProvider locale={locale} messages={{ customerClips }}>
      <ShareClipFlow locale={locale} />
    </NextIntlClientProvider>
  );
}
