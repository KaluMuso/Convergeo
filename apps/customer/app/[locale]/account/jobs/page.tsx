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

import type { Metadata } from "next";

type JobSummary = {
  id: string;
  category: string;
  category_label: string;
  description: string;
  status: string;
  created_at: string;
  budget_band_min_ngwee: number | null;
  budget_band_max_ngwee: number | null;
};

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "services", "quotes.list.title", {
    index: false,
    follow: false,
  });
}

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function AccountJobsPage({ params }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const { accountId, accessToken } = await getAccountListSession(locale);
  const baseMessages = await getMessages();
  const servicesMessages = await loadNamespace(locale as Locale, "services");
  const messages = {
    ...baseMessages,
    services: servicesMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "services" }) as {
    (key: string, values?: Record<string, string | number>): string;
    has(key: string): boolean;
  };

  const jobsResult = await fetchAccountAuthorizedJson(accessToken, "/jobs", (body) => {
    return (body as { items?: JobSummary[] }).items ?? [];
  });

  if (!jobsResult.ok) {
    return (
      <AccountListBoundary accountId={accountId}>
        <AccountListRefreshError
          labels={{
            title: t("quotes.list.loadFailedTitle"),
            body: t("quotes.list.loadFailedBody"),
            retry: t("quotes.list.retry"),
          }}
          testId="account-jobs-load-error"
        />
      </AccountListBoundary>
    );
  }

  const jobs = jobsResult.data;

  if (jobs.length === 0) {
    return (
      <AccountListBoundary accountId={accountId}>
        <section
          aria-labelledby="account-jobs-empty-heading"
          className="space-y-4 overflow-x-clip rounded border border-border bg-surface p-4 py-8 text-center lg:p-5"
        >
          <h2 id="account-jobs-empty-heading" className="font-display text-h2 text-display-ink">
            {t("quotes.list.emptyTitle")}
          </h2>
          <p className="text-sm text-text-2">{t("quotes.list.emptyBody")}</p>
          <LinkButton
            href={`/${locale}/services/post-job`}
            variant="primary"
            className="mx-auto w-full max-w-xs justify-center px-5 text-sm sm:w-auto"
            LinkComponent={Link}
          >
            {t("quotes.list.postJobCta")}
          </LinkButton>
        </section>
      </AccountListBoundary>
    );
  }

  return (
    <AccountListBoundary accountId={accountId}>
      <section
        aria-labelledby="account-jobs-heading"
        className="space-y-4 overflow-x-clip sm:space-y-6"
      >
        <header className="space-y-1">
          <h2 id="account-jobs-heading" className="font-display text-h2 text-display-ink">
            {t("quotes.list.title")}
          </h2>
          <p className="text-sm text-text-2">{t("quotes.list.intro")}</p>
        </header>

        <ul className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {jobs.map((job) => (
            <li key={job.id}>
              <article className="flex flex-col gap-3 rounded border border-border bg-surface p-4 lg:p-5">
                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase tracking-wide text-text-2">
                    {t.has(`categories.${job.category}`)
                      ? t(`categories.${job.category}`)
                      : job.category_label}
                  </p>
                  <p className="text-sm font-medium text-display-ink">{job.description}</p>
                  <p className="text-xs text-text-2">
                    {t("quotes.list.posted", {
                      date: formatLusakaDate(new Date(job.created_at), locale),
                    })}
                    {" · "}
                    {t("quotes.list.status", {
                      status: t(`quotes.status.${job.status}`),
                    })}
                  </p>
                </div>
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <p className="min-w-0 text-xs text-text-2">
                    {job.budget_band_min_ngwee != null || job.budget_band_max_ngwee != null
                      ? t("quotes.list.budget", {
                          min:
                            job.budget_band_min_ngwee != null
                              ? formatK(job.budget_band_min_ngwee)
                              : "—",
                          max:
                            job.budget_band_max_ngwee != null
                              ? formatK(job.budget_band_max_ngwee)
                              : "—",
                        })
                      : t("quotes.list.budgetFlexible")}
                  </p>
                  <LinkButton
                    href={`/${locale}/account/jobs/${job.id}`}
                    variant="secondary"
                    className="w-full shrink-0 justify-center border-primary px-4 text-sm text-primary sm:w-auto"
                    LinkComponent={Link}
                  >
                    {t("quotes.list.compareCta")}
                  </LinkButton>
                </div>
              </article>
            </li>
          ))}
        </ul>
      </section>
    </AccountListBoundary>
  );
}
