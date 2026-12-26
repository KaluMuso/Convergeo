"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError, createApiClient } from "@vergeo/config";
import { formatK, formatLusakaDate } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../lib/api-base-url";
import { VendorEmptyState, VendorErrorState } from "../_components/async-state";
import { VendorPage } from "../_components/vendor-page";
import { canOpenJobQuoteForm, showJobQuoteSummary } from "../_lib/job-quote-ui";
import { Badge, Button, FormField, Input, Spinner } from "../listings/new/_lib/ui";

import { BookedJobs } from "./_components/booked-jobs";
import { jobCategoryLabel, type BookedJob } from "./_lib/booked-job";

type QuoteItem = {
  id: string;
  job_id: string;
  provider_vendor_id: string;
  amount_ngwee: number;
  message: string | null;
  status: string;
  expires_at: string | null;
  created_at: string;
};

type MatchedJob = {
  id: string;
  category: string;
  category_label: string;
  service_area: string | null;
  description: string;
  preferred_date: string | null;
  budget_band_min_ngwee: number | null;
  budget_band_max_ngwee: number | null;
  status: string;
  created_at: string;
  own_quote: QuoteItem | null;
};

type QuoteDraft = {
  amount: string;
  message: string;
  validityDays: string;
};

const EMPTY_DRAFT: QuoteDraft = { amount: "", message: "", validityDays: "7" };

function createJobsClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });
  return {
    listMatchedJobs(): Promise<{ items: MatchedJob[] }> {
      return client.request<{ items: MatchedJob[] }>("/provider/jobs");
    },
    listBookedJobs(): Promise<{ items: BookedJob[] }> {
      return client.request<{ items: BookedJob[] }>("/provider/booked-jobs");
    },
    submitQuote(
      jobId: string,
      payload: {
        amount_ngwee: number;
        message?: string;
        validity_days: number;
      },
    ): Promise<{ quote: QuoteItem }> {
      return client.request<{ quote: QuoteItem }>(`/jobs/${jobId}/quotes`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    withdrawQuote(quoteId: string): Promise<{ quote: QuoteItem }> {
      return client.request<{ quote: QuoteItem }>(`/quotes/${quoteId}/withdraw`, {
        method: "POST",
      });
    },
  };
}

function zmwDecimalToNgwee(input: string): number {
  const cleaned = input.replace(/,/g, "").trim();
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(cleaned);
  if (!match) {
    throw new Error("invalid_zmw_decimal");
  }
  const major = BigInt(match[1] ?? "0");
  const minorPart = match[2] ?? "00";
  const minor = BigInt(minorPart.padEnd(2, "0"));
  return Number(major * 100n + minor);
}

function formatBudgetLine(
  job: MatchedJob,
  t: ReturnType<typeof useTranslations<"vendor.requests.jobs">>,
): string {
  const { budget_band_min_ngwee: min, budget_band_max_ngwee: max } = job;
  if (min != null && max != null) {
    return t("budgetRange", { min: formatK(min), max: formatK(max) });
  }
  if (min != null) {
    return t("budgetFrom", { min: formatK(min) });
  }
  if (max != null) {
    return t("budgetUpTo", { max: formatK(max) });
  }
  return t("budgetOpen");
}

type PageProps = {
  params: Promise<{ locale: string }>;
};

export default function VendorJobsPage({ params }: PageProps) {
  const [locale, setLocale] = useState("en");
  const t = useTranslations("vendor.jobs");
  const tR = useTranslations("vendor.requests.jobs");
  const tEmpty = useTranslations("vendor.boards.states.jobs");
  const tCommon = useTranslations("common");
  const tSignIn = useTranslations("vendor.profile.actions");
  const { session, loading: sessionLoading } = useSession();
  const [jobs, setJobs] = useState<MatchedJob[]>([]);
  const [booked, setBooked] = useState<BookedJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [bookedFailed, setBookedFailed] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, QuoteDraft>>({});
  const [submittingJobId, setSubmittingJobId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    void params.then(({ locale: nextLocale }) => setLocale(nextLocale));
  }, [params]);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const jobsClient = useMemo(() => createJobsClient(getToken), [getToken]);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    try {
      // One list can fail without hiding the other.
      const [matched, won] = await Promise.allSettled([
        jobsClient.listMatchedJobs(),
        jobsClient.listBookedJobs(),
      ]);
      const wonJobs = won.status === "fulfilled" ? won.value.items : [];
      const wonIds = new Set(wonJobs.map((job) => job.id));
      setBooked(wonJobs);
      setBookedFailed(won.status === "rejected");
      setJobs(
        matched.status === "fulfilled"
          ? matched.value.items.filter((job) => !wonIds.has(job.id))
          : [],
      );
      setLoadFailed(matched.status === "rejected");
    } finally {
      setLoading(false);
    }
  }, [jobsClient]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }
    void loadJobs();
  }, [loadJobs, session, sessionLoading]);

  const draftFor = (jobId: string): QuoteDraft => drafts[jobId] ?? EMPTY_DRAFT;

  const patchDraft = (jobId: string, patch: Partial<QuoteDraft>) => {
    setDrafts((current) => ({
      ...current,
      [jobId]: { ...draftFor(jobId), ...patch },
    }));
  };

  const quoteStatusLabel = (status: string): string => {
    const key = `quoteStatus.${status}` as "quoteStatus.submitted";
    if (tR.has(key)) {
      return tR(key);
    }
    return tR("quoteStatus.unknown", { status });
  };

  const handleSubmitQuote = async (jobId: string) => {
    setFormError(null);
    const draft = draftFor(jobId);
    let amountNgwee: number;
    try {
      amountNgwee = zmwDecimalToNgwee(draft.amount);
      if (amountNgwee <= 0) {
        setFormError(t("quoteForm.amountInvalid"));
        return;
      }
    } catch {
      setFormError(t("quoteForm.amountInvalid"));
      return;
    }

    const days = Number.parseInt(draft.validityDays, 10);
    if (!Number.isFinite(days) || days < 1 || days > 30) {
      setFormError(t("quoteForm.validityInvalid"));
      return;
    }

    setSubmittingJobId(jobId);
    try {
      await jobsClient.submitQuote(jobId, {
        amount_ngwee: amountNgwee,
        message: draft.message.trim() || undefined,
        validity_days: days,
      });
      setDrafts((current) => ({ ...current, [jobId]: EMPTY_DRAFT }));
      setActiveJobId(null);
      await loadJobs();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setFormError(t("errors.notMatched"));
      } else if (err instanceof ApiError && err.status === 409) {
        setFormError(t("errors.alreadyQuoted"));
      } else {
        setFormError(t("errors.submitFailed"));
      }
    } finally {
      setSubmittingJobId(null);
    }
  };

  const handleWithdraw = async (quoteId: string, jobId: string) => {
    setSubmittingJobId(jobId);
    try {
      await jobsClient.withdrawQuote(quoteId);
      await loadJobs();
    } catch {
      setActionError(t("errors.withdrawFailed"));
    } finally {
      setSubmittingJobId(null);
    }
  };

  if (sessionLoading || loading) {
    return (
      <VendorPage width="full">
        <div className="flex min-h-[40vh] items-center justify-center">
          <Spinner label={t("loading")} />
        </div>
      </VendorPage>
    );
  }

  if (!session) {
    return (
      <VendorPage width="full">
        <VendorErrorState
          title={t("authRequired")}
          action={
            <Link
              className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
              href={`/${locale}/login`}
              data-testid="jobs-sign-in"
            >
              {tSignIn("signIn")}
            </Link>
          }
          data-testid="jobs-auth-error-state"
        />
      </VendorPage>
    );
  }

  if (loadFailed) {
    return (
      <VendorPage width="full">
        <VendorErrorState
          title={tEmpty("errorTitle")}
          body={tEmpty("errorBody")}
          retryLabel={tCommon("common.retry")}
          onRetry={() => {
            setLoading(true);
            void loadJobs();
          }}
          data-testid="jobs-error-state"
        />
      </VendorPage>
    );
  }

  const servicesCta = (
    <Link
      href={`/${locale}/services`}
      className="press-scale inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] sm:w-auto"
    >
      {tEmpty("emptyCta")}
    </Link>
  );

  return (
    <VendorPage width="full" className="gap-3">
      <header className="space-y-1">
        <p className="text-xs font-medium uppercase tracking-wide text-text-2">{t("eyebrow")}</p>
        <h1 className="font-display text-h2 text-display-ink">{t("title")}</h1>
        <p className="text-sm text-text-2">{t("intro")}</p>
      </header>

      {actionError ? <p className="text-sm text-danger">{actionError}</p> : null}

      {bookedFailed ? (
        <p className="text-sm text-danger" role="alert">
          {t("booked.loadFailed")}
        </p>
      ) : null}
      <BookedJobs jobs={booked} locale={locale} />

      {booked.length > 0 && jobs.length > 0 ? (
        <h2 className="text-base font-semibold text-text">{t("booked.openTitle")}</h2>
      ) : null}
      {jobs.length === 0 && booked.length > 0 ? null : jobs.length === 0 ? (
        <VendorEmptyState
          illustration="no-results"
          title={tEmpty("emptyTitle")}
          body={tEmpty("emptyBody")}
          action={servicesCta}
          data-testid="jobs-empty-state"
        />
      ) : (
        <ul className="space-y-4">
          {jobs.map((job) => {
            const draft = draftFor(job.id);
            const submitting = submittingJobId === job.id;
            const quoteStatus = job.own_quote?.status ?? null;
            const allowQuoteForm = canOpenJobQuoteForm(job.own_quote);
            const showSummary = showJobQuoteSummary(job.own_quote);

            return (
              <li key={job.id} className="space-y-3 rounded border border-border bg-surface p-4">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="new" label={jobCategoryLabel(job, t)} />
                    {quoteStatus ? (
                      <Badge variant="free" label={quoteStatusLabel(quoteStatus)} />
                    ) : (
                      <Badge variant="public" label={t("status.new")} />
                    )}
                  </div>
                  <p className="text-sm font-medium text-display-ink">{job.description}</p>
                  <Link
                    href={`/${locale}/jobs/${job.id}`}
                    className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline"
                  >
                    {t("viewJob")}
                  </Link>
                  <p className="text-sm text-text-2">{formatBudgetLine(job, tR)}</p>
                  {job.preferred_date ? (
                    <p className="text-sm text-text-2">
                      {tR("preferredDate", {
                        date: formatLusakaDate(new Date(job.preferred_date), locale),
                      })}
                    </p>
                  ) : null}
                  <p className="text-sm text-text-2">
                    {t("posted", {
                      date: formatLusakaDate(new Date(job.created_at), locale),
                    })}
                  </p>
                </div>

                {showSummary && job.own_quote ? (
                  <div className="space-y-2 rounded bg-bg-2 p-3">
                    <p className="font-mono text-sm text-display-ink">
                      {t("yourQuote", {
                        amount: formatK(job.own_quote.amount_ngwee),
                      })}
                    </p>
                    {job.own_quote.message ? (
                      <p className="text-sm text-text-2">{job.own_quote.message}</p>
                    ) : null}
                    {job.own_quote.status === "submitted" ? (
                      <Button
                        type="button"
                        variant="secondary"
                        loading={submitting}
                        loadingLabel={t("quoteForm.withdrawing")}
                        disabled={submitting}
                        onClick={() => void handleWithdraw(job.own_quote!.id, job.id)}
                      >
                        {t("quoteForm.withdraw")}
                      </Button>
                    ) : null}
                  </div>
                ) : null}

                {allowQuoteForm && activeJobId === job.id ? (
                  <div className="space-y-3 border-t border-border pt-3">
                    <FormField id={`amount-${job.id}`} label={t("quoteForm.amountLabel")}>
                      <Input
                        inputMode="decimal"
                        placeholder={t("quoteForm.amountPlaceholder")}
                        value={draft.amount}
                        onChange={(event) => patchDraft(job.id, { amount: event.target.value })}
                      />
                    </FormField>
                    <FormField id={`message-${job.id}`} label={t("quoteForm.messageLabel")}>
                      <Input
                        value={draft.message}
                        onChange={(event) => patchDraft(job.id, { message: event.target.value })}
                        placeholder={t("quoteForm.messagePlaceholder")}
                      />
                    </FormField>
                    <FormField id={`validity-${job.id}`} label={t("quoteForm.validityLabel")}>
                      <Input
                        inputMode="numeric"
                        value={draft.validityDays}
                        onChange={(event) =>
                          patchDraft(job.id, {
                            validityDays: event.target.value,
                          })
                        }
                      />
                    </FormField>
                    {formError && activeJobId === job.id ? (
                      <p className="text-sm text-danger">{formError}</p>
                    ) : null}
                    <div className="flex gap-2">
                      <Button
                        type="button"
                        loading={submitting}
                        loadingLabel={t("quoteForm.submitting")}
                        disabled={submitting}
                        onClick={() => void handleSubmitQuote(job.id)}
                      >
                        {t("quoteForm.submit")}
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        loadingLabel={t("quoteForm.cancel")}
                        disabled={submitting}
                        onClick={() => {
                          setActiveJobId(null);
                          setFormError(null);
                        }}
                      >
                        {t("quoteForm.cancel")}
                      </Button>
                    </div>
                  </div>
                ) : allowQuoteForm ? (
                  <Button
                    type="button"
                    loadingLabel={t("quoteForm.open")}
                    onClick={() => {
                      setActiveJobId(job.id);
                      setFormError(null);
                    }}
                  >
                    {t("quoteForm.open")}
                  </Button>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </VendorPage>
  );
}
