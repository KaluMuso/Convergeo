import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { NextIntlClientProvider } from "next-intl";
import { setRequestLocale } from "next-intl/server";

import { absoluteApiUrl } from "../../../lib/api-base-url";
import { customerClipsEnabled } from "../../../lib/customer-clips/flag-server";
import { fetchJson } from "../../../lib/fetch-json";
import { buildPageMetadata } from "../../../lib/page-title";

import { CustomerClipsFeed } from "./_components/customer-clips-feed";
import { CustomerClipsFeedError } from "./_components/feed-states";

import type { CustomerClipFeedPage } from "../../../lib/customer-clips/types";
import type { Metadata } from "next";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "customerClips", "feed.title", { index: false, follow: true });
}

type PageProps = { params: Promise<{ locale: string }> };

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function CustomerClipsPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) return null;
  setRequestLocale(locale);

  if (!(await customerClipsEnabled())) {
    notFound();
  }

  const messages = await loadNamespace(locale as Locale, "customerClips");
  const feedUrl = absoluteApiUrl("/customer-clips");

  let page: CustomerClipFeedPage | null = null;
  if (feedUrl) {
    try {
      page = await fetchJson<CustomerClipFeedPage>(feedUrl, { next: { revalidate: 60 } });
    } catch {
      page = null;
    }
  }

  return (
    <NextIntlClientProvider locale={locale} messages={{ customerClips: messages }}>
      {page ? (
        <CustomerClipsFeed initialItems={page.items} initialCursor={page.next_cursor} />
      ) : (
        <CustomerClipsFeedError />
      )}
    </NextIntlClientProvider>
  );
}
