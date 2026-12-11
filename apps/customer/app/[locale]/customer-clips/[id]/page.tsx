import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { NextIntlClientProvider } from "next-intl";
import { setRequestLocale } from "next-intl/server";

import { absoluteApiUrl } from "../../../../lib/api-base-url";
import { customerClipsEnabled } from "../../../../lib/customer-clips/flag-server";
import { fetchJson } from "../../../../lib/fetch-json";
import { buildPageMetadata } from "../../../../lib/page-title";

import { CustomerClipDetail } from "./_components/customer-clip-detail";

import type { CustomerClipPublic } from "../../../../lib/customer-clips/types";
import type { Metadata } from "next";

type PageProps = { params: Promise<{ locale: string; id: string }> };

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "customerClips", "feed.title", { index: false, follow: false });
}

export default async function CustomerClipDetailPage({ params }: PageProps) {
  const { locale, id } = await params;
  if (!LOCALES.includes(locale as Locale)) return null;
  setRequestLocale(locale);

  if (!(await customerClipsEnabled())) {
    notFound();
  }

  const messages = await loadNamespace(locale as Locale, "customerClips");
  const url = absoluteApiUrl(`/customer-clips/${encodeURIComponent(id)}`);
  let clip: CustomerClipPublic | null = null;
  if (url) {
    try {
      clip = await fetchJson<CustomerClipPublic>(url);
    } catch {
      clip = null;
    }
  }

  if (!clip) {
    notFound();
  }

  return (
    <NextIntlClientProvider locale={locale} messages={{ customerClips: messages }}>
      <CustomerClipDetail clip={clip} />
    </NextIntlClientProvider>
  );
}
