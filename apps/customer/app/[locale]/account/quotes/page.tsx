import { formatK, formatLusakaDate, loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { AccountListBoundary } from "../_components/account-list-boundary";
import { AccountListRefreshError } from "../_components/account-list-refresh-error";
import { getAccountListSession } from "../_components/account-list-server";
import { fetchAccountAuthorizedJson } from "../_components/account-server-fetch";

import type { RfqThread } from "../../../../lib/rfq-api";
import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "account", "listingQuotes.list.title", {
    index: false,
    follow: false,
  });
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountListingQuotesPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const { accountId, accessToken } = await getAccountListSession(locale);
  const baseMessages = await getMessages();
  const accountMessages = await loadNamespace(locale as Locale, "account");
  const messages = {
    ...baseMessages,
    account: accountMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({
    locale,
    messages,
    namespace: "account.listingQuotes",
  }) as (key: string, values?: Record<string, string | number>) => string;

  const quoteResult = await fetchAccountAuthorizedJson(
    accessToken,
    "/rfq?party=customer&limit=50",
    (body) => {
      const items = (body as { items?: RfqThread[] }).items ?? [];
      return items.filter((thread) => thread.listing_id != null || thread.service_id != null);
    },
  );

  if (!quoteResult.ok) {
    return (
      <AccountListBoundary accountId={accountId}>
        <AccountListRefreshError
          labels={{
            title: t("list.loadFailedTitle"),
            body: t("list.loadFailedBody"),
            retry: t("list.retry"),
          }}
          testId="account-quotes-load-error"
        />
      </AccountListBoundary>
    );
  }

  const threads = quoteResult.data;

  if (threads.length === 0) {
    return (
      <AccountListBoundary accountId={accountId}>
        <section className="space-y-4 rounded border border-border bg-surface p-4 py-8 text-center lg:p-5">
          <h2 className="font-display text-h2 text-display-ink">{t("list.emptyTitle")}</h2>
          <p className="text-sm text-text-2">{t("list.emptyBody")}</p>
          <LinkButton
            href={`/${locale}/search`}
            variant="primary"
            className="px-5 text-sm"
            LinkComponent={Link}
          >
            {t("list.browseCta")}
          </LinkButton>
        </section>
      </AccountListBoundary>
    );
  }

  return (
    <AccountListBoundary accountId={accountId}>
      <section className="space-y-4 sm:space-y-6">
        <header className="space-y-1">
          <h2 className="font-display text-h2 text-display-ink">{t("list.title")}</h2>
          <p className="text-sm text-text-2">{t("list.intro")}</p>
        </header>

        <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {threads.map((thread) => (
            <li key={thread.id}>
              <article className="flex flex-col gap-3 rounded border border-border bg-surface p-4 lg:p-5">
                <div className="space-y-1">
                  <p className="text-sm font-medium text-display-ink line-clamp-2">
                    {thread.requested_details}
                  </p>
                  <p className="text-xs text-text-2">
                    {t("list.posted", {
                      date: formatLusakaDate(new Date(thread.created_at), locale),
                    })}
                    {" · "}
                    {t("list.status", { status: t(`status.${thread.status}`) })}
                  </p>
                  {thread.quote_price_ngwee !== null ? (
                    <p className="text-sm font-mono text-text">
                      {t("list.quotedPrice", {
                        amount: formatK(thread.quote_price_ngwee),
                      })}
                    </p>
                  ) : null}
                </div>
                <LinkButton
                  href={`/${locale}/account/quotes/${thread.id}`}
                  variant="secondary"
                  className="shrink-0 self-end border-primary px-4 text-sm text-primary"
                  LinkComponent={Link}
                >
                  {t("list.viewCta")}
                </LinkButton>
              </article>
            </li>
          ))}
        </ul>
      </section>
    </AccountListBoundary>
  );
}
