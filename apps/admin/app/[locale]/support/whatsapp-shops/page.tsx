import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminSectionPageMetadata } from "../../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../../lib/admin-translator";
import { AdminPage } from "../../_components/admin-page";

import { WhatsAppShops } from "./_components/WhatsAppShops";

import type { Metadata } from "next";

type PageProps = { params: Promise<{ locale: string }> };

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminSectionPageMetadata(locale, "admin.support.whatsappShops");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function WhatsAppShopsPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.support.whatsappShops");
  return (
    <AdminPage title={t("title")} subtitle={t("subtitle")}>
      <WhatsAppShops locale={locale} />
    </AdminPage>
  );
}
