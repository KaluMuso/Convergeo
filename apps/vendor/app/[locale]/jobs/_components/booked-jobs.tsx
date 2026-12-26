"use client";

import { formatK, formatLusakaDate } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { Badge } from "../../listings/new/_lib/ui";
import { jobCategoryLabel, STAGE_BADGE, type BookedJob } from "../_lib/booked-job";

function BookedJobCard({ job, locale }: { job: BookedJob; locale: string }) {
  const t = useTranslations("vendor.jobs");
  return (
    <li className="space-y-1 rounded border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="public" label={jobCategoryLabel(job, t)} />
        <Badge variant={STAGE_BADGE[job.stage]} label={t(`booked.stage.${job.stage}`)} />
      </div>
      <p className="line-clamp-3 break-words text-sm font-medium text-display-ink">
        {job.description}
      </p>
      <p className="text-sm text-text-2">
        {t("booked.price", { amount: formatK(job.total_ngwee) })}
      </p>
      {job.preferred_date ? (
        <p className="text-sm text-text-2">
          {t("booked.when", { date: formatLusakaDate(new Date(job.preferred_date), locale) })}
        </p>
      ) : null}
      <Link
        href={`/${locale}/jobs/${job.id}`}
        className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline"
      >
        {t("booked.open")}
      </Link>
    </li>
  );
}

/** Jobs this shop won. Open ones are always visible, finished ones are folded away. */
export function BookedJobs({ jobs, locale }: { jobs: BookedJob[]; locale: string }) {
  const t = useTranslations("vendor.jobs.booked");
  const open = jobs.filter((job) => job.stage !== "completed");
  const finished = jobs.filter((job) => job.stage === "completed");
  if (jobs.length === 0) {
    return null;
  }
  return (
    <section className="space-y-3" aria-labelledby="booked-jobs-heading" data-testid="booked-jobs">
      <h2 id="booked-jobs-heading" className="text-base font-semibold text-text">
        {t("title")}
      </h2>
      {open.length > 0 ? (
        <ul className="space-y-3">
          {open.map((job) => (
            <BookedJobCard key={job.id} job={job} locale={locale} />
          ))}
        </ul>
      ) : null}
      {finished.length > 0 ? (
        <details>
          <summary className="flex min-h-11 cursor-pointer items-center text-sm font-medium text-primary">
            {t("finished", { count: finished.length })}
          </summary>
          <ul className="mt-2 space-y-3">
            {finished.map((job) => (
              <BookedJobCard key={job.id} job={job} locale={locale} />
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
