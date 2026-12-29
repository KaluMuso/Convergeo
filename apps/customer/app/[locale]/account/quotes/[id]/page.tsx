import { randomUUID } from "node:crypto";

import { LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { buildPageMetadata } from "../../../../../lib/page-title";
import { AccountListRefreshError } from "../../_components/account-list-refresh-error";
import { getAccountAccessToken, getAccountTranslator } from "../../_components/account-server";
import { QuoteDetailClient } from "../_components/quote-detail-client";

import type { RfqThread } from "../../../../../lib/rfq-api";
import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string; id: string }>;
};

type ThreadFetchResult =
  { kind: "ok"; thread: RfqThread } | { kind: "not_found" } | { kind: "error" };

async function fetchThread(accessToken: string, threadId: string): Promise<ThreadFetchResult> {
  const base = getApiBaseUrl();
  if (!base) {
    return { kind: "error" };
  }
  try {
    const response = await fetch(`${base}/rfq/${encodeURIComponent(threadId)}`, {
      headers: { Authorization: `Bearer ${accessToken}` },
      cache: "no-store",
    });
    if (response.status === 404) {
      return { kind: "not_found" };
    }
    if (!response.ok) {
      return { kind: "error" };
    }
    return { kind: "ok", thread: (await response.json()) as RfqThread };
  } catch {
    return { kind: "error" };
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "account", "listingQuotes.detail.title", {
    index: false,
    follow: false,
  });
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountListingQuoteDetailPage({ params }: PageProps) {
  const { locale, id } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const accessToken = await getAccountAccessToken(locale);
  const t = await getAccountTranslator(locale);
  const threadResult = await fetchThread(accessToken, id);

  if (threadResult.kind === "error") {
    return (
      <AccountListRefreshError
        labels={{
          title: t("listingQuotes.detail.loadFailedTitle"),
          body: t("listingQuotes.detail.loadFailedBody"),
          retry: t("listingQuotes.detail.retry"),
        }}
        testId="account-quote-detail-load-error"
      />
    );
  }

  if (
    threadResult.kind === "not_found" ||
    (threadResult.thread.listing_id == null && threadResult.thread.service_id == null)
  ) {
    notFound();
  }

  return <QuoteDetailClient locale={locale} threadId={id} refreshKey={randomUUID()} />;
}
