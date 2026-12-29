"use client";

import { formatK, formatLusakaDate } from "@vergeo/i18n";
import { ErrorState } from "@vergeo/ui/src/error-state";
import { Spinner } from "@vergeo/ui/src/spinner";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useSession } from "../../../../../lib/customer-session";
import { createRfqApiClient, type RfqThread } from "../../../../../lib/rfq-api";

import { AcceptListingQuote } from "./accept-listing-quote";
import { canAcceptListingQuote, listingQuoteDisplayStatus } from "./listing-quote-status";
import { isListingRfqThread, isServiceRfqThread } from "./rfq-thread-kind";

export function QuoteDetailClient({
  locale,
  threadId,
  refreshKey,
}: {
  locale: string;
  threadId: string;
  refreshKey: string;
}) {
  const { session, loading, generation } = useSession();
  const t = useTranslations("account.listingQuotes");

  if (loading || !session) {
    return (
      <section className="flex min-h-[30vh] items-center justify-center">
        <Spinner label={t("detail.loading")} />
      </section>
    );
  }

  return (
    <CurrentAccountQuote
      key={`${generation}:${session.user.id}:${threadId}:${refreshKey}`}
      locale={locale}
      threadId={threadId}
      userId={session.user.id}
      accessToken={session.access_token}
    />
  );
}

function CurrentAccountQuote({
  locale,
  threadId,
  userId,
  accessToken,
}: {
  locale: string;
  threadId: string;
  userId: string;
  accessToken: string;
}) {
  const t = useTranslations("account.listingQuotes");
  const [thread, setThread] = useState<RfqThread | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const loadId = useRef(0);
  const client = useMemo(() => createRfqApiClient(() => accessToken), [accessToken]);

  const reloadThread = useCallback(() => {
    const currentLoad = ++loadId.current;
    setThread(null);
    setLoading(true);
    setLoadFailed(false);
    void client.getThread(threadId).then(
      (response) => {
        if (loadId.current !== currentLoad) return;
        // The API owns authorization; check the returned identity too before rendering it.
        setThread(
          response.id === threadId &&
            response.customer_id === userId &&
            (isListingRfqThread(response) || isServiceRfqThread(response))
            ? response
            : null,
        );
        setLoadFailed(false);
        setLoading(false);
      },
      () => {
        if (loadId.current !== currentLoad) return;
        setThread(null);
        setLoadFailed(true);
        setLoading(false);
      },
    );
  }, [client, threadId, userId]);

  useEffect(() => {
    reloadThread();
    return () => {
      loadId.current += 1;
    };
  }, [reloadThread]);

  if (loading) {
    return (
      <section className="flex min-h-[30vh] items-center justify-center">
        <Spinner label={t("detail.loading")} />
      </section>
    );
  }

  if (loadFailed || !thread) {
    return (
      <ErrorState
        title={t("detail.loadFailedTitle")}
        body={loadFailed ? t("detail.loadFailedBody") : t("status.error")}
        retryLabel={t("detail.retry")}
        onRetry={reloadThread}
        data-testid="account-quote-detail-client-error"
        className="w-full rounded-xl border border-border bg-surface py-10"
      />
    );
  }

  const displayStatus = listingQuoteDisplayStatus(thread);
  const listingRfq = isListingRfqThread(thread);
  const serviceRfq = isServiceRfqThread(thread);
  const showAccept = listingRfq && canAcceptListingQuote(thread);
  const packageName = thread.package_snapshot?.name;

  return (
    <section className="space-y-6">
      <header className="space-y-2">
        <Link
          href={`/${locale}/account/quotes`}
          className="text-sm font-medium text-primary underline-offset-2 hover:underline"
        >
          {t("detail.back")}
        </Link>
        <h2 className="font-display text-h2 text-display-ink">{t("detail.title")}</h2>
        <p className="text-sm text-text-2">
          {t("detail.statusLabel")}: {t(`status.${displayStatus}`)}
        </p>
      </header>

      <article className="space-y-3 rounded border border-border bg-surface p-4">
        {serviceRfq ? (
          <p className="text-xs font-medium uppercase tracking-wide text-text-3">
            {t("detail.kindService")}
          </p>
        ) : listingRfq ? (
          <p className="text-xs font-medium uppercase tracking-wide text-text-3">
            {t("detail.kindProduct")}
          </p>
        ) : null}
        {packageName ? (
          <p className="text-sm font-medium text-display-ink">
            {t("detail.packageLabel", { name: packageName })}
          </p>
        ) : null}
        <h3 className="text-sm font-medium text-text-2">{t("detail.requestLabel")}</h3>
        <p className="text-sm text-text">{thread.requested_details}</p>
        {thread.quote_price_ngwee !== null ? (
          <p className="text-sm font-mono text-display-ink">
            {t("detail.quotedPrice", {
              amount: formatK(thread.quote_price_ngwee),
            })}
          </p>
        ) : null}
        {thread.quote_valid_until ? (
          <p className="text-xs text-text-2">
            {t("detail.validUntil", {
              date: formatLusakaDate(new Date(thread.quote_valid_until), locale),
            })}
          </p>
        ) : null}
      </article>

      {displayStatus === "pending" ? (
        <p className="text-sm text-text-2" data-testid="listing-quote-pending">
          {serviceRfq ? t("detail.servicePendingBody") : t("detail.pendingBody")}
        </p>
      ) : null}

      {displayStatus === "quoted_expired" ? (
        <p className="text-sm text-danger" data-testid="listing-quote-expired">
          {t("detail.expiredBody")}
        </p>
      ) : null}

      {displayStatus === "accepted" ? (
        <div className="space-y-2" data-testid="listing-quote-accepted">
          <p className="text-sm text-text-2">{t("detail.acceptedBody")}</p>
          <Link
            href={`/${locale}/cart`}
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
          >
            {t("detail.viewCart")}
          </Link>
        </div>
      ) : null}

      {displayStatus === "rejected" ? (
        <p className="text-sm text-text-2" data-testid="listing-quote-rejected">
          {t("detail.rejectedBody")}
        </p>
      ) : null}

      {showAccept ? <AcceptListingQuote locale={locale} thread={thread} /> : null}

      {serviceRfq && displayStatus === "quoted" ? (
        <p className="text-sm text-text-2" data-testid="service-quote-accept-pilot-gap">
          {t("detail.serviceAcceptPilotGap")}
        </p>
      ) : null}
    </section>
  );
}
