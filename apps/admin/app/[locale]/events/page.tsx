import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../lib/admin-translator";
import { AdminHubCard } from "../_components/admin-hub-card";
import { AdminPage } from "../_components/admin-page";

import { AdvanceDebts } from "./_components/AdvanceDebts";
import { HighValueQueue } from "./_components/HighValueQueue";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminNavPageMetadata(locale, "events");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function HighValueEventsPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.events");

  return (
    <AdminPage title={t("title")} subtitle={t("subtitle")}>
      <AdminHubCard
        href={`/${locale}/events/approvals`}
        title={t("approvals.title")}
        body={t("approvals.linkBody")}
      />
      <HighValueQueue />
      <AdvanceDebts />
    </AdminPage>
  );
}
