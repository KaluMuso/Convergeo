import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminSectionPageMetadata } from "../../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../../lib/admin-translator";
import { AdminPage } from "../../_components/admin-page";

import { BookedJobsBoard } from "./_components/BookedJobsBoard";
import { OpenRequestsBoard } from "./_components/OpenRequestsBoard";

import type { Metadata } from "next";

type PageProps = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminSectionPageMetadata(locale, "admin.boards.views.serviceRequests");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function OpenRequestsPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.boards.views.serviceRequests");
  const tBooked = await getAdminTranslator(locale, "admin.boards.views.bookedJobs");
  return (
    <AdminPage title={t("title")} subtitle={t("subtitle")}>
      <OpenRequestsBoard locale={locale} />
      <section className="space-y-3" aria-labelledby="booked-jobs-heading">
        <div className="space-y-1">
          <h2 id="booked-jobs-heading" className="font-display text-h2 text-display-ink">
            {tBooked("title")}
          </h2>
          <p className="text-sm text-muted">{tBooked("subtitle")}</p>
        </div>
        <BookedJobsBoard locale={locale} />
      </section>
    </AdminPage>
  );
}
