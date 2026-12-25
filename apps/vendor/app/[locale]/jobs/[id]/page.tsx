"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError, createApiClient } from "@vergeo/config";
import { formatK, formatLusakaDate } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { VendorErrorState } from "../../_components/async-state";
import { VendorPage } from "../../_components/vendor-page";
import { Badge, Button, Spinner } from "../../listings/new/_lib/ui";
import { CustomerContact, type CustomerDetails } from "../_components/customer-contact";
import { DeclineJob } from "../_components/decline-job";
import { jobCategoryLabel, STAGE_BADGE, type BookedJob } from "../_lib/booked-job";

type ProviderJob = {
  job: {
    id: string;
    category: string;
    category_label: string;
    service_area: string | null;
    description: string;
    preferred_date: string | null;
    own_quote: { amount_ngwee: number } | null;
    status: string;
  };
  booked: BookedJob | null;
  /** Sent by the API only while the job is paid for and not finished. */
  customer?: CustomerDetails | null;
};

type PageProps = {
  params: Promise<{ locale: string; id: string }>;
};

export default function VendorJobPage({ params }: PageProps) {
  const t = useTranslations("services.completion.provider");
  const tJobs = useTranslations("vendor.jobs");
  const tCommon = useTranslations("common");
  const tSignIn = useTranslations("vendor.profile.actions");
  const { session, loading: sessionLoading } = useSession();
  const [route, setRoute] = useState<{ locale: string; id: string } | null>(null);
  const [detail, setDetail] = useState<ProviderJob | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void params.then(setRoute);
  }, [params]);

  const locale = route?.locale ?? "en";
  const jobId = route?.id;
  const token = session?.access_token ?? null;
  const client = useMemo(
    () => createApiClient({ baseUrl: getApiBaseUrl(), getToken: () => token }),
    [token],
  );

  const load = useCallback(async () => {
    if (!jobId || !token) {
      return;
    }
    setLoadError(null);
    try {
      setDetail(await client.request<ProviderJob>(`/provider/jobs/${jobId}`));
    } catch (err) {
      const gone = err instanceof ApiError && [403, 404, 422].includes(err.status);
      setLoadError(gone ? t("errors.notFound") : tJobs("booked.loadFailed"));
    }
  }, [client, jobId, t, tJobs, token]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleMarkComplete = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await client.request(`/jobs/${jobId}/complete`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setDetail((current) =>
        current?.booked
          ? { ...current, booked: { ...current.booked, stage: "to_confirm" } }
          : current,
      );
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError(t("errors.notProvider"));
      } else if (err instanceof ApiError && err.status === 404) {
        setError(t("errors.notFound"));
      } else if (err instanceof ApiError && err.code === "service.not_paid") {
        setError(t("errors.notPaid"));
      } else if (err instanceof ApiError && err.status === 429) {
        setError(t("errors.rateLimited"));
      } else {
        setError(t("errors.generic"));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const backLink = (
    <Link
      href={`/${locale}/jobs`}
      className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline"
    >
      {t("backToJobs")}
    </Link>
  );

  if (!sessionLoading && !session) {
    return (
      <VendorPage width="full">
        <VendorErrorState
          title={tJobs("authRequired")}
          action={
            <Link
              className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
              href={`/${locale}/login`}
            >
              {tSignIn("signIn")}
            </Link>
          }
          data-testid="job-auth-error-state"
        />
      </VendorPage>
    );
  }

  if (loadError) {
    return (
      <VendorPage width="full">
        <VendorErrorState
          title={loadError}
          retryLabel={tCommon("common.retry")}
          onRetry={() => void load()}
          action={backLink}
          data-testid="job-error-state"
        />
      </VendorPage>
    );
  }

  if (!detail) {
    return (
      <VendorPage width="full">
        <div className="flex min-h-[40vh] items-center justify-center">
          <Spinner label={tJobs("loading")} />
        </div>
      </VendorPage>
    );
  }

  const { job, booked } = detail;
  const price = booked?.total_ngwee ?? job.own_quote?.amount_ngwee ?? null;

  return (
    <VendorPage width="full" className="gap-3">
      <header className="space-y-1">
        <h1 className="font-display text-h2 text-display-ink">{t("title")}</h1>
        <p className="text-sm text-text-2">{t("intro")}</p>
      </header>

      <section className="space-y-2 rounded border border-border bg-surface p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="public" label={jobCategoryLabel(job, tJobs)} />
          {booked ? (
            <Badge
              variant={STAGE_BADGE[booked.stage]}
              label={tJobs(`booked.stage.${booked.stage}`)}
            />
          ) : null}
        </div>
        <p className="whitespace-pre-line break-words text-base text-display-ink">
          {job.description}
        </p>
        {job.service_area ? (
          <p className="text-sm text-text-2">{tJobs("booked.where", { area: job.service_area })}</p>
        ) : null}
        {job.preferred_date ? (
          <p className="text-sm text-text-2">
            {tJobs("booked.when", {
              date: formatLusakaDate(new Date(job.preferred_date), locale),
            })}
          </p>
        ) : null}
        {price !== null ? (
          <p className="text-sm font-medium text-text">
            {tJobs("booked.price", { amount: formatK(price) })}
          </p>
        ) : null}
      </section>

      {detail.customer ? <CustomerContact customer={detail.customer} /> : null}

      <section
        className="space-y-3 rounded border border-border bg-surface p-4"
        aria-live="polite"
        data-testid="job-next-step"
        data-stage={booked?.stage ?? "not_booked"}
      >
        <p className="text-sm text-text">
          {booked
            ? tJobs(`booked.next.${booked.stage}`)
            : ["open", "quoted"].includes(job.status)
              ? tJobs("booked.notBooked")
              : tJobs("booked.closed")}
        </p>
        {error ? <p className="text-sm text-danger">{error}</p> : null}
        {booked?.stage === "to_do" ? (
          <div className="space-y-1">
            <Button
              type="button"
              variant="primary"
              className="min-h-12 w-full sm:w-auto"
              loading={submitting}
              loadingLabel={t("marking")}
              disabled={submitting}
              onClick={() => void handleMarkComplete()}
            >
              {t("markCta")}
            </Button>
            <p className="text-xs text-text-3">{t("markHint")}</p>
          </div>
        ) : null}
        {booked?.stage === "to_do" || booked?.stage === "unpaid" ? (
          <DeclineJob
            orderId={booked.order_id}
            paid={booked.stage === "to_do"}
            client={client}
            onDeclined={() => void load()}
          />
        ) : null}
        {backLink}
      </section>
    </VendorPage>
  );
}
