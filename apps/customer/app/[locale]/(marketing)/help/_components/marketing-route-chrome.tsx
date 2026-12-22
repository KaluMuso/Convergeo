"use client";

import { useReportClientError } from "@vergeo/observability";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { reloadOnceForChunkError } from "../../../../../lib/chunk-reload";
import { resolveMarketingErrorCopy } from "../../../../../lib/marketing-error-copy";
import { MARKETING_MAIN_SHELL_CLASS } from "../../../../../lib/marketing-main-shell";

type MarketingRouteErrorProps = {
  error: Error & { digest?: string };
  reset: () => void;
  testId?: string;
};

/**
 * Segment error UI for marketing routes (help, beta, book-a-visit, legal). Stays
 * inside the marketing layout so header chrome remains usable.
 */
export function MarketingRouteError({
  error,
  reset,
  testId = "marketing-route-error",
}: MarketingRouteErrorProps) {
  const params = useParams();
  const locale = typeof params?.locale === "string" ? params.locale : "en";
  const copy = resolveMarketingErrorCopy(locale);

  useEffect(() => {
    reloadOnceForChunkError(error);
  }, [error]);

  useReportClientError(
    error,
    { boundary: "route", application: "customer" },
    { apiBaseUrl: getApiBaseUrl(), locale },
  );

  return (
    <main
      id="marketing-main"
      data-testid={testId}
      role="alert"
      className="mx-auto flex min-h-[50dvh] w-full max-w-xl flex-col items-start justify-center gap-3 overflow-x-hidden px-4 py-10 sm:px-6"
    >
      <p
        aria-hidden="true"
        className="m-0 font-display text-[clamp(3rem,14vw,5rem)] font-extrabold leading-none text-accent"
      >
        {copy.code}
      </p>
      <h1 className="m-0 font-display text-h1 font-bold text-display-ink">{copy.heading}</h1>
      <p className="m-0 max-w-prose text-body text-text-2">{copy.body}</p>
      <div className="mt-2 flex w-full flex-col gap-3 sm:flex-row sm:flex-wrap">
        <button
          className="inline-flex min-h-11 items-center justify-center rounded bg-primary px-5 text-body font-semibold text-[var(--primary-btn-fg)] hover:bg-[var(--primary-btn-hover)] focus-visible:shadow-focusRing focus-visible:outline-none"
          onClick={reset}
          type="button"
        >
          {copy.retry}
        </button>
        <LinkButton href={`/${locale}`} variant="secondary" LinkComponent={Link}>
          {copy.home}
        </LinkButton>
        <LinkButton href={`/${locale}/help`} variant="secondary" LinkComponent={Link}>
          {copy.help}
        </LinkButton>
      </div>
    </main>
  );
}

type MarketingRouteLoadingProps = {
  testId: string;
  /** Screen-reader label; skeleton stays aria-hidden. */
  label: string;
  variant?: "article" | "form" | "help";
};

export function MarketingRouteLoading({
  testId,
  label,
  variant = "article",
}: MarketingRouteLoadingProps) {
  return (
    <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} max-w-6xl`}>
      <div
        className="motion-fade mx-auto max-w-3xl"
        role="status"
        aria-live="polite"
        data-testid={testId}
      >
        <span className="sr-only">{label}</span>
        <div aria-hidden="true" className="flex flex-col gap-4">
          <Skeleton shape="line" width="40%" height="1rem" />
          <Skeleton shape="line" width="85%" height="2rem" />
          {variant === "help" ? (
            <>
              <Skeleton shape="block" height="3rem" className="w-full rounded-lg" />
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {Array.from({ length: 4 }, (_, i) => (
                  <Skeleton key={i} shape="block" height="5.5rem" className="w-full rounded-lg" />
                ))}
              </div>
            </>
          ) : null}
          {variant === "form" ? (
            <>
              <Skeleton shape="block" height="3rem" className="w-full rounded-lg" />
              <Skeleton shape="block" height="3rem" className="w-full rounded-lg" />
              <Skeleton shape="block" height="2.75rem" className="w-40 rounded-lg" />
            </>
          ) : null}
          {variant === "article"
            ? Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} shape="line" width={`${92 - i * 10}%`} />
              ))
            : null}
        </div>
      </div>
    </main>
  );
}
