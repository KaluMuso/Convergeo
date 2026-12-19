"use client";

import { useReportClientError } from "@vergeo/observability";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { reloadOnceForChunkError } from "../../../../lib/chunk-reload";
import { resolveMarketingErrorCopy } from "../../../../lib/marketing-error-copy";

type MarketingRouteErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
};

/**
 * Marketing-segment error boundary. Sits inside the marketing layout so help,
 * legal, contact and sell pages keep the unified header while recovering.
 */
export function MarketingRouteError({ error, reset }: MarketingRouteErrorProps) {
  const params = useParams();
  const locale = typeof params?.locale === "string" ? params.locale : "en";
  const copy = resolveMarketingErrorCopy(locale);

  useEffect(() => {
    reloadOnceForChunkError(error);
  }, [error]);

  useReportClientError(
    error,
    { boundary: "route", application: "customer", segment: "marketing" },
    { apiBaseUrl: getApiBaseUrl(), locale },
  );

  return (
    <main
      id="marketing-main"
      data-testid="marketing-error"
      role="alert"
      className="mx-auto flex min-h-[50dvh] w-full max-w-xl flex-col items-start justify-center gap-4 px-4 py-16 sm:px-6"
    >
      <p
        aria-hidden="true"
        className="m-0 font-display text-[clamp(4.5rem,18vw,8rem)] font-extrabold leading-none tracking-tight text-accent"
      >
        {copy.code}
      </p>
      <h1 className="m-0 font-display text-h1 font-bold text-display-ink">{copy.heading}</h1>
      <p className="m-0 max-w-prose text-body text-text-2">{copy.body}</p>
      <div className="mt-2 flex w-full flex-col gap-3 sm:flex-row sm:flex-wrap">
        <button
          className="inline-flex min-h-11 items-center justify-center rounded bg-primary px-5 text-body font-semibold text-[var(--primary-btn-fg)] hover:bg-[var(--primary-btn-hover)]"
          onClick={reset}
          type="button"
        >
          {copy.retry}
        </button>
        <LinkButton href={`/${locale}`} variant="secondary" LinkComponent={Link}>
          {copy.home}
        </LinkButton>
        <LinkButton href={`/${locale}/help`} variant="ghost" LinkComponent={Link}>
          {copy.help}
        </LinkButton>
      </div>
    </main>
  );
}
