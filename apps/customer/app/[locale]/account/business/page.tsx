import { LOCALES, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";
import { setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { fetchPilotHideConfig } from "../../../../lib/pilot-hide-config";
import { AccountListRefreshError } from "../_components/account-list-refresh-error";
import { getAccountAccessToken, getAccountTranslator } from "../_components/account-server";

import { createBusinessApiClient, type BusinessStatus } from "./_components/business-api";
import { BusinessApplyForm } from "./_components/business-apply-form";

import type { Metadata } from "next";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "account", "business.title", { index: false, follow: false });
}

type PageProps = {
  params: Promise<{ locale: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

const EMPTY_STATUS: BusinessStatus = {
  has_application: false,
  status: null,
  eligible: false,
  legal_name: null,
  registration_no: null,
  tpin: null,
  reviewer_notes: null,
};

export default async function AccountBusinessPage({ params }: PageProps) {
  const { locale } = await params;
  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }
  setRequestLocale(locale);
  const pilotHide = await fetchPilotHideConfig();
  if (!pilotHide.businessBuyers) {
    notFound();
  }

  const accessToken = await getAccountAccessToken(locale);
  const t = await getAccountTranslator(locale);

  const api = createBusinessApiClient(() => accessToken);
  let status: BusinessStatus;
  let loadFailed = false;
  try {
    status = await api.getStatus();
  } catch {
    status = EMPTY_STATUS;
    loadFailed = true;
  }

  if (loadFailed) {
    return (
      <section className="flex flex-col gap-6">
        <header className="flex flex-col gap-1">
          <h2 className="font-display text-h2 text-display-ink">{t("business.title")}</h2>
          <p className="text-sm text-text-2">{t("business.description")}</p>
        </header>
        <AccountListRefreshError
          labels={{
            title: t("business.loadFailedTitle"),
            body: t("business.loadFailedBody"),
            retry: t("business.retry"),
          }}
          testId="account-business-load-error"
        />
      </section>
    );
  }

  const statusKey = status.status ?? "none";
  const showForm = statusKey === "none" || statusKey === "rejected";

  const formLabels = {
    legalNameLabel: t("business.legalNameLabel"),
    legalNamePlaceholder: t("business.legalNamePlaceholder"),
    registrationLabel: t("business.registrationLabel"),
    registrationPlaceholder: t("business.registrationPlaceholder"),
    tpinLabel: t("business.tpinLabel"),
    tpinPlaceholder: t("business.tpinPlaceholder"),
    submit: t("business.submit"),
    submitting: t("business.submitting"),
    resubmit: t("business.resubmit"),
    submitted: t("business.submitted"),
    errorRequired: t("business.errors.required"),
    errorFailed: t("business.errors.failed"),
    errorRateLimited: t("business.errors.rateLimited"),
    errorAlreadyDecided: t("business.errors.alreadyDecided"),
  };

  return (
    <section className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h2 className="font-display text-h2 text-display-ink">{t("business.title")}</h2>
        <p className="text-sm text-text-2">{t("business.description")}</p>
      </header>

      <div className="flex items-center gap-2 rounded-lg border border-border bg-bg-2 px-3 py-2 text-sm">
        <span className="text-text-2">{t("business.statusLabel")}</span>
        <span className="font-semibold text-text">{t(`business.status.${statusKey}`)}</span>
      </div>

      {statusKey === "pending" || statusKey === "suspended" ? (
        <div className="flex flex-col gap-2 rounded-lg border border-border bg-surface p-4">
          <p className="font-semibold text-text">{t("business.pendingTitle")}</p>
          <p className="text-sm text-text-2">{t("business.pendingBody")}</p>
        </div>
      ) : null}

      {statusKey === "rejected" && status.reviewer_notes ? (
        <div className="flex flex-col gap-1 rounded-lg border border-border bg-surface p-4">
          <p className="text-sm font-semibold text-text">{t("business.reviewerNotesLabel")}</p>
          <p className="text-sm text-text-2">{status.reviewer_notes}</p>
        </div>
      ) : null}

      {showForm ? (
        <div className="max-w-2xl">
          <BusinessApplyForm
            locale={locale}
            initial={status}
            labels={formLabels}
            accessToken={accessToken}
          />
        </div>
      ) : null}
    </section>
  );
}
