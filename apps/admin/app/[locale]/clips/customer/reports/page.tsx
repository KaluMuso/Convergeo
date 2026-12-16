import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminSectionPageMetadata } from "../../../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../../../lib/admin-translator";
import { clipsCustomerEnabled } from "../../../../../lib/clips-customer-flag";
import { ClipsAudienceNav } from "../../_components/ClipsAudienceNav";
import { CustomerClipReportsQueue } from "../../_components/CustomerClipReportsQueue";
import { CustomerClipsSubnav } from "../../_components/CustomerClipsSubnav";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminSectionPageMetadata(locale, "admin.clips.customer.reports", "title");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function CustomerClipReportsPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.clips.customer.reports");
  const customerEnabled = await clipsCustomerEnabled();

  return (
    <div className="space-y-4">
      <ClipsAudienceNav locale={locale} audience="customer" customerEnabled={customerEnabled} />
      <CustomerClipsSubnav locale={locale} active="reports" />
      <header className="space-y-1">
        <h1 className="font-serif text-xl text-text">{t("title")}</h1>
        <p className="text-sm text-muted">{t("intro")}</p>
      </header>
      <CustomerClipReportsQueue />
    </div>
  );
}
