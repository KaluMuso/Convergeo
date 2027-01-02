import { LOCALES } from "@vergeo/i18n";
import { setRequestLocale } from "next-intl/server";

import { adminNavPageMetadata } from "../../../lib/admin-page-metadata";
import { getAdminTranslator } from "../../../lib/admin-translator";
import { AdminBoardLinks } from "../_components/admin-board-links";
import { AdminPage } from "../_components/admin-page";

import { SupportWorkspace } from "./_components/SupportWorkspace";

import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
};

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  return adminNavPageMetadata(locale, "support");
}

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export default async function SupportPage({ params }: PageProps) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getAdminTranslator(locale, "admin.support");
  const tReturns = await getAdminTranslator(locale, "admin.boards.views.returnsInProgress");
  const tOutbox = await getAdminTranslator(locale, "admin.boards.views.whatsappOutbox");

  return (
    <AdminPage title={t("title")} subtitle={t("subtitle")}>
      <AdminBoardLinks
        links={[
          {
            href: `/${locale}/orders/returns`,
            label: tReturns("title"),
            anyOf: ["support.manage"],
          },
          {
            href: `/${locale}/support/whatsapp-outbox`,
            label: tOutbox("title"),
            anyOf: ["support.manage"],
          },
          // Full admins only: no single permission opens the shop numbers.
          { href: `/${locale}/support/whatsapp-shops`, label: t("whatsappShops.title"), anyOf: [] },
        ]}
      />
      <SupportWorkspace locale={locale} />
    </AdminPage>
  );
}
